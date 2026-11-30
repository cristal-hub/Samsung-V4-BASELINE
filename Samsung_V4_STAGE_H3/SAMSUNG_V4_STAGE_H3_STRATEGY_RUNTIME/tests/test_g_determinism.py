# tests/test_g_determinism.py
# SAMSUNG V4 — STAGE H.3. Детерминизм и replay (ТЗ H.3 §9, §15).
#
# Одинаковые: Definition, Profile, начальное состояние,
# последовательность событий, порядок исполнения ->
# одинаковые: состояние, результат обработки, журнал runtime events,
# execution trace.
#
# Дополнительно доказывается (ТЗ §9): случайно сгенерированный
# runtime_instance_id НЕ влияет на стратегическое вычисление —
# state payload и trace двух экземпляров с разными генераторами
# идентификаторов побитово совпадают.

import json

import pytest

from strategy_runtime import (
    RuntimeEventType,
    RuntimeManager,
    SequentialIdGenerator,
    make_uuid_runtime_instance_id,
)

from tests_helpers import BAR_1, BAR_2, canonical_event

CANONICAL_PLAN = (
    (1, RuntimeEventType.SESSION_STARTED, {}),
    (2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}),
    (3, RuntimeEventType.BAR_CLOSED, {"bar": BAR_1}),
    (4, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}),
    (5, RuntimeEventType.BAR_CLOSED, {"bar": BAR_2}),
)


def _run_full_sequence(instance, *, source="historical_feed_run_a",
                       instrument_id="sber", execution_run_id="run_a",
                       stream_epoch=1):
    outputs = []
    for sequence, event_type, payload in CANONICAL_PLAN:
        result = instance.process_event(canonical_event(
            sequence, event_type, payload,
            instrument_id=instrument_id, source=source,
            execution_run_id=execution_run_id,
            stream_epoch=stream_epoch))
        outputs.append(dict(result.block_outputs))
    return outputs


def _canonical(value):
    return json.dumps(jsonable(value), sort_keys=True, ensure_ascii=True)


def _state_content(instance):
    """Контент состояния без аудиторских счётчиков (для replay-сравнений).

    state_version и event_stream_epoch — аудиторские монотонные
    счётчики (версия состояния и номер потока; продолжаются/сменяются
    при reset), поэтому сравнивается ВЫЧИСЛИТЕЛЬНЫЙ контент: курсоры,
    счётчики событий, состояния блоков.
    """
    payload = jsonable(instance.state_payload())
    payload.pop("state_version")
    payload.pop("event_stream_epoch")
    return payload


def _trace_content_of_current_epoch(instance):
    """Контент журнала ТЕКУЩЕГО потока без аудиторских счётчиков.

    Финальная корректировка H.3.1: журнал append-only, после сброса
    он содержит историю прежнего потока и запись сброса, поэтому
    вычислительный контент сравнивается по СЕГМЕНТУ ТЕКУЩЕГО потока
    (записи событий с stream_epoch == текущий epoch; запись сброса —
    аудиторская, в вычислительный контент не входит).
    """
    current_epoch = instance.state_payload()["event_stream_epoch"]
    entries = [
        jsonable(entry)
        for entry in instance.execution_trace()
        if entry["kind"] == "event"
        and entry["stream_epoch"] == current_epoch
    ]
    for entry in entries:
        entry.pop("state_version_after", None)
        entry.pop("stream_epoch", None)
    return entries


from validators.immutability import jsonable_copy as jsonable


def _make_active_instance(manager, definition, profile, passport,
                          specification_registry, executive_registry,
                          instrument_id="sber", execution_run_id="run_a"):
    instance = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id=instrument_id, execution_run_id=execution_run_id)
    instance.initialize()
    instance.start()
    return instance


def test_replay_twice_identical_state_trace_outputs(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    first = _make_active_instance(manager, definition, profile, passport,
                                  specification_registry, executive_registry)
    outputs_first = _run_full_sequence(first)
    second_manager = RuntimeManager(id_generator=SequentialIdGenerator())
    second = _make_active_instance(
        second_manager, definition, profile, passport,
        specification_registry, executive_registry)
    outputs_second = _run_full_sequence(second)
    # Одинаковый результат обработки каждого события.
    assert _canonical(outputs_first) == _canonical(outputs_second)
    # Одинаковое состояние (state_sha256 — канонический отпечаток).
    assert first.state_sha256() == second.state_sha256()
    # Одинаковый execution trace (побитово).
    assert _canonical(first.execution_trace()) == \
        _canonical(second.execution_trace())
    # Полные snapshot-конверты (с identity) тоже совпадают: оба
    # экземпляра созданы детерминированными генераторами.
    assert _canonical(first.snapshot()) == _canonical(second.snapshot())


def test_generated_instance_id_does_not_affect_computation(
        definition, profile, passport, specification_registry,
        executive_registry):
    """ТЗ §9: случайные идентификаторы не влияют на результат."""
    manager_uuid = RuntimeManager(id_generator=make_uuid_runtime_instance_id)
    manager_seq = RuntimeManager(id_generator=SequentialIdGenerator())
    uuid_instance = _make_active_instance(
        manager_uuid, definition, profile, passport, specification_registry,
        executive_registry)
    seq_instance = _make_active_instance(
        manager_seq, definition, profile, passport, specification_registry,
        executive_registry)
    assert uuid_instance.runtime_instance_id != \
        seq_instance.runtime_instance_id
    outputs_uuid = _run_full_sequence(uuid_instance)
    outputs_seq = _run_full_sequence(seq_instance)
    assert _canonical(outputs_uuid) == _canonical(outputs_seq)
    assert uuid_instance.state_sha256() == seq_instance.state_sha256()
    assert _canonical(uuid_instance.execution_trace()) == \
        _canonical(seq_instance.execution_trace())
    # state payload не содержит runtime_instance_id вовсе.
    assert "runtime_instance_id" not in \
        _canonical(uuid_instance.state_payload())


def test_replay_after_reset_matches_fresh_run(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Replay после reset воспроизводит КОНТЕНТ состояния и журнала.

    state_version/event_stream_epoch — аудиторские счётчики, монотонные
    по построению (reset их продолжают/сменяют), поэтому сравнивается
    контент: счётчики, курсоры, состояния блоков и записи журнала без
    счётчиков. События после reset доставляются В НОВОМ потоке
    (epoch 2, последовательность с 1) — корректировка H.3.1.
    """
    fresh = _make_active_instance(manager, definition, profile, passport,
                                  specification_registry, executive_registry)
    _run_full_sequence(fresh)

    second_manager = RuntimeManager(id_generator=SequentialIdGenerator())
    replayed = _make_active_instance(
        second_manager, definition, profile, passport,
        specification_registry, executive_registry)
    _run_full_sequence(replayed)
    assert replayed.state_version == 6
    replayed.reset()  # накопленное состояние потеряно (версия 6 -> 7,
    #                    поток сменён: epoch 1 -> 2)
    assert replayed.state_version == 7
    assert replayed.state_payload()["event_stream_epoch"] == 2
    replayed.initialize()  # RESET -> INITIALIZED (версия 7 -> 8)
    assert replayed.state_version == 8
    replayed.start()
    _run_full_sequence(replayed, stream_epoch=2)
    # Одинаковый контент состояния после replay.
    assert _state_content(replayed) == _state_content(fresh)
    # Append-only журнал (финальная корректировка H.3.1): журнал
    # replayed содержит историю epoch 1 (5 записей), запись сброса
    # и события epoch 2 (5 записей); свежий прогон — 5 записей epoch 1.
    replay_trace = replayed.execution_trace()
    assert len(replay_trace) == 11
    assert [entry["kind"] for entry in replay_trace] == \
        ["event"] * 5 + ["reset"] + ["event"] * 5
    assert replay_trace[5]["trigger"] == "api"
    assert replay_trace[5]["stream_epoch_after"] == 2
    # Вычислительный контент журнала ТЕКУЩЕГО потока совпадает с
    # журналом свежего прогона (запись сброса — аудиторская, история
    # прежнего потока — законная часть append-only журнала replayed).
    assert _trace_content_of_current_epoch(replayed) == \
        _trace_content_of_current_epoch(fresh)
    # Версия монотонна: 8 (после reset+init) + 5 событий = 13.
    assert replayed.state_version == 13


def test_replay_with_reset_is_deterministic_including_epoch(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Одинаковая последовательность операций (включая reset) даёт
    ПОБИТОВО одинаковое состояние, ВКЛЮЧАЯ номер потока (epoch —
    детерминированная функция последовательности сбросов,
    корректировка H.3.1)."""
    def scripted(manager_):
        instance = _make_active_instance(
            manager_, definition, profile, passport,
            specification_registry, executive_registry)
        _run_full_sequence(instance, stream_epoch=1)
        instance.reset()
        instance.initialize()
        instance.start()
        _run_full_sequence(instance, stream_epoch=2)
        return instance

    first = scripted(manager)
    second = scripted(RuntimeManager(id_generator=SequentialIdGenerator()))
    assert first.state_payload()["event_stream_epoch"] == 2
    assert second.state_payload()["event_stream_epoch"] == 2
    # Полное состояние (вместе с аудиторскими счётчиками) совпадает.
    assert first.state_sha256() == second.state_sha256()
    assert _canonical(first.snapshot()) == _canonical(second.snapshot())
    # Финальная корректировка H.3.1: replay детерминирован ВМЕСТЕ С
    # ЗАПИСЯМИ СБРОСА — полный append-only журнал (история epoch 1 +
    # запись сброса + события epoch 2) побитово совпадает у двух
    # экземпляров, исполнивших одинаковую последовательность операций.
    assert _canonical(first.execution_trace()) == \
        _canonical(second.execution_trace())
    trace = first.execution_trace()
    assert len(trace) == 11
    assert [entry["kind"] for entry in trace] == \
        ["event"] * 5 + ["reset"] + ["event"] * 5
    assert trace[5]["trigger"] == "api"
    assert trace[5]["stream_epoch_after"] == 2
    assert trace[6]["sequence_number"] == 1
    assert trace[6]["stream_epoch"] == 2
    assert trace[-1]["stream_epoch"] == 2


def test_interleaved_instances_match_solo_runs(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """События другого экземпляра не меняют результаты этого."""
    solo = _make_active_instance(manager, definition, profile, passport,
                                 specification_registry, executive_registry,
                                 instrument_id="sber")
    solo_outputs = _run_full_sequence(solo)
    solo_sha = solo.state_sha256()
    solo_trace = _canonical(solo.execution_trace())

    manager2 = RuntimeManager(id_generator=SequentialIdGenerator())
    a = _make_active_instance(manager2, definition, profile, passport,
                              specification_registry, executive_registry,
                              instrument_id="sber")
    b = _make_active_instance(manager2, definition, profile, passport,
                              specification_registry, executive_registry,
                              instrument_id="gazp",
                              execution_run_id="run_a")
    interleaved_outputs = []
    for sequence, event_type, payload in CANONICAL_PLAN:
        b.process_event(canonical_event(sequence, event_type, payload,
                                        instrument_id="gazp",
                                        execution_run_id="run_a"))
        result = a.process_event(canonical_event(
            sequence, event_type, payload, instrument_id="sber",
            execution_run_id="run_a"))
        interleaved_outputs.append(dict(result.block_outputs))
    assert _canonical(interleaved_outputs) == _canonical(solo_outputs)
    assert a.state_sha256() == solo_sha
    assert _canonical(a.execution_trace()) == solo_trace


def test_no_hidden_nondeterminism_sources_in_trace(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Журнал исполнения не содержит системного времени и случайности:
    все метки — из контракта события; запись детерминирована содержимым."""
    first = _make_active_instance(manager, definition, profile, passport,
                                  specification_registry, executive_registry)
    _run_full_sequence(first)
    trace = first.execution_trace()
    forbidden = ("wall_time", "timestamp_now", "uuid", "random")
    for entry in trace:
        flat = _canonical(entry)
        for token in forbidden:
            assert token not in flat
    assert [entry["event_time"] for entry in trace] == [
        "2026-01-02T10:00:00Z", "2026-01-02T10:01:00Z",
        "2026-01-02T10:02:00Z", "2026-01-02T10:03:00Z",
        "2026-01-02T10:04:00Z"]


def test_same_sequence_on_second_instrument_same_results(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Тот же план событий на другом инструменте даёт идентичные
    результаты вычисления (инструмент — часть identity, не логики)."""
    sber = _make_active_instance(manager, definition, profile, passport,
                                 specification_registry, executive_registry,
                                 instrument_id="sber")
    gazp = _make_active_instance(manager, definition, profile, passport,
                                 specification_registry, executive_registry,
                                 instrument_id="gazp",
                                 execution_run_id="run_a")
    outputs_sber = _run_full_sequence(sber, instrument_id="sber")
    outputs_gazp = _run_full_sequence(gazp, instrument_id="gazp")
    assert _canonical(outputs_sber) == _canonical(outputs_gazp)
    assert sber.state_sha256() == gazp.state_sha256()

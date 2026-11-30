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
                       instrument_id="sber"):
    outputs = []
    for sequence, event_type, payload in CANONICAL_PLAN:
        result = instance.process_event(canonical_event(
            sequence, event_type, payload,
            instrument_id=instrument_id, source=source))
        outputs.append(dict(result.block_outputs))
    return outputs


def _canonical(value):
    return json.dumps(jsonable(value), sort_keys=True, ensure_ascii=True)


def _state_content(instance):
    """Контент состояния без аудиторской версии (для replay-сравнений)."""
    payload = jsonable(instance.state_payload())
    payload.pop("state_version")
    return payload


def _trace_content(instance):
    """Контент журнала без аудиторских версий (для replay-сравнений)."""
    entries = jsonable(instance.execution_trace())
    for entry in entries:
        entry.pop("state_version_after", None)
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

    state_version/state_version_after — аудиторская версия, монотонная
    по построению (reset её продолжают), поэтому сравнивается контент:
    счётчики, курсоры, состояния блоков и записи журнала без версий.
    """
    fresh = _make_active_instance(manager, definition, profile, passport,
                                  specification_registry, executive_registry)
    _run_full_sequence(fresh)

    replayed = _make_active_instance(
        manager, definition, profile, passport, specification_registry,
        executive_registry, execution_run_id="run_b")
    _run_full_sequence(replayed)
    assert replayed.state_version == 6
    replayed.reset()  # накопленное состояние потеряно (версия 6 -> 7)
    assert replayed.state_version == 7
    replayed.initialize()  # RESET -> INITIALIZED (версия 7 -> 8)
    assert replayed.state_version == 8
    replayed.start()
    _run_full_sequence(replayed)
    # Одинаковый контент состояния после replay.
    assert _state_content(replayed) == _state_content(fresh)
    assert _trace_content(replayed) == _trace_content(fresh)
    # Версия монотонна: 8 (после reset+init) + 5 событий = 13.
    assert replayed.state_version == 13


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
                                        instrument_id="gazp"))
        result = a.process_event(canonical_event(
            sequence, event_type, payload, instrument_id="sber"))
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

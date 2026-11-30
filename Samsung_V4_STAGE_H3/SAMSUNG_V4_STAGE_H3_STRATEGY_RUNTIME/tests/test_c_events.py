# tests/test_c_events.py
# SAMSUNG V4 — STAGE H.3. Обработка событий (ТЗ H.3 §6, §15).
#
# Проверяются РЕАЛЬНЫЕ эффекты обработки:
#   * корректная последовательность — счётчики/состояния блоков растут;
#   * дубликаты event_id — DuplicateEvent, состояние не меняется;
#   * out-of-order (пропуск и «назад») — OutOfOrderEvent;
#   * нарушение временного порядка — OutOfOrderEvent;
#   * чужой инструмент — InstrumentMismatch;
#   * некорректный payload — InvalidEvent;
#   * политика повторной доставки: отклонённое событие НЕ помечается
#     обработанным — корректное событие принимается после отказа;
#   * RESET_REQUESTED — контролируемый сброс событием.

import pytest

from strategy_runtime import (
    DuplicateEvent,
    ExecutionRunMismatch,
    InvalidEvent,
    InvalidLifecycleTransition,
    InstrumentMismatch,
    OutOfOrderEvent,
    LifecycleStatus,
    RuntimeEventType,
)

from tests_helpers import BAR_1, BAR_2, canonical_event, time_for


def _state_fingerprint(instance):
    return (instance.state_version, instance.state_sha256(),
            instance.lifecycle_status.value)


# --- корректная последовательность -------------------------------------------

def test_canonical_sequence_processes_deterministically(active_instance):
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.SESSION_STARTED, {}))
    instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    result = instance.process_event(canonical_event(3, RuntimeEventType.BAR_CLOSED, {"bar": BAR_1}))
    instance.process_event(canonical_event(4, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}))
    instance.process_event(canonical_event(5, RuntimeEventType.BAR_CLOSED, {"bar": BAR_2}))
    assert instance.state_payload()["session_open"] is True
    assert instance.state_payload()["last_price"] == 101.0
    assert instance.state_payload()["last_bar"] == BAR_2
    assert instance.state_payload()["events_processed"] == 5
    assert instance.state_version == 6  # 1 после init + 5 событий
    # Блоки: const_value=3.5; counter считает ВСЕ обработанные события
    # (включая сессионные); price_delta — по цене/барам (первая цена
    # даёт delta=None). Результат result — событие 3.
    assert result.block_outputs["const_value"] == {"value": 3.5}
    assert result.block_outputs["counter"] == {"count": 3, "linear_value": 7.0}
    # Финальное состояние после всех пяти событий.
    assert instance.state_payload()["blocks"]["counter"] == {"count": 5}
    assert instance.state_payload()["blocks"]["price_delta"] == {
        "last_price": 100.0, "updates": 4}
    trace = instance.execution_trace()
    assert len(trace) == 5
    assert [entry["sequence_number"] for entry in trace] == [1, 2, 3, 4, 5]
    assert trace[2]["block_outputs"]["price_delta"] == {"delta": 0.5}
    assert trace[4]["block_outputs"]["price_delta"] == {"delta": -1.0}


def test_session_lifecycle_flags_enforced(active_instance):
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.SESSION_STARTED, {}))
    fingerprint = _state_fingerprint(instance)
    with pytest.raises(InvalidEvent):
        instance.process_event(canonical_event(2, RuntimeEventType.SESSION_STARTED, {}, event_id="evt-0002-dup"))
    assert _state_fingerprint(instance) == fingerprint
    instance.process_event(canonical_event(2, RuntimeEventType.SESSION_ENDED, {}))
    assert instance.state_payload()["session_open"] is False
    fingerprint = _state_fingerprint(instance)
    with pytest.raises(InvalidEvent):
        instance.process_event(canonical_event(3, RuntimeEventType.SESSION_ENDED, {}, event_id="evt-0003-close"))
    assert _state_fingerprint(instance) == fingerprint


# --- дубликаты ------------------------------------------------------------------

def test_duplicate_event_id_rejected_no_state_change(active_instance):
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    fingerprint = _state_fingerprint(instance)
    with pytest.raises(DuplicateEvent):
        instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}, event_id="evt-0001"))
    assert _state_fingerprint(instance) == fingerprint
    assert "evt-0001" in instance.state_payload()["processed_event_ids"]


def test_duplicate_check_precedes_sequence_check(active_instance):
    """Политика дубликатов явная: повтор event_id отклоняется как
    DuplicateEvent даже с «неправильным» sequence_number."""
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    with pytest.raises(DuplicateEvent):
        instance.process_event(canonical_event(7, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}, event_id="evt-0001"))


# --- последовательность и время -------------------------------------------------

def test_sequence_gap_rejected(active_instance):
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    fingerprint = _state_fingerprint(instance)
    with pytest.raises(OutOfOrderEvent):
        instance.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}))
    assert _state_fingerprint(instance) == fingerprint


def test_sequence_backwards_rejected(active_instance):
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}))
    fingerprint = _state_fingerprint(instance)
    with pytest.raises(OutOfOrderEvent):
        instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 102.0}, event_id="evt-back"))
    assert _state_fingerprint(instance) == fingerprint


def test_time_backwards_rejected_same_sequence_expected(active_instance):
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    fingerprint = _state_fingerprint(instance)
    with pytest.raises(OutOfOrderEvent):
        instance.process_event(canonical_event(
            2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0},
            event_id="evt-time-back", event_time="2026-01-02T09:59:00Z"))
    assert _state_fingerprint(instance) == fingerprint


def test_equal_timestamps_allowed(active_instance):
    """Равные метки времени допускаются (тик и бар одного шага)."""
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    instance.process_event(canonical_event(
        2, RuntimeEventType.BAR_CLOSED, {"bar": BAR_1},
        event_id="evt-same-time", event_time=time_for(1)))
    assert instance.state_payload()["events_processed"] == 2


def test_first_sequence_must_be_one(active_instance):
    with pytest.raises(OutOfOrderEvent):
        active_instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    assert active_instance.state_payload()["events_processed"] == 0


# --- инструмент -----------------------------------------------------------------

def test_foreign_instrument_rejected(active_instance):
    fingerprint = _state_fingerprint(active_instance)
    with pytest.raises(InstrumentMismatch):
        active_instance.process_event(canonical_event(
            1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0},
            instrument_id="gazp"))
    assert _state_fingerprint(active_instance) == fingerprint


# --- некорректные события (контракт RuntimeEvent.from_mapping) --------------------

def test_unknown_event_type_rejected():
    from strategy_runtime import make_event
    base = dict(event_id="evt-unknown", instrument_id="sber",
                event_time=time_for(1), sequence_number=1,
                payload={}, source="feed", execution_run_id="run_a",
                stream_epoch=1)
    with pytest.raises(InvalidEvent):
        make_event(event_type="TOTALLY_UNKNOWN", **base)
    with pytest.raises(InvalidEvent):
        make_event(event_type=123, **base)


def test_invalid_payloads_rejected():
    from strategy_runtime import make_event
    base = dict(event_id="evt-bad", event_type=RuntimeEventType.MARKET_DATA_UPDATE,
                instrument_id="sber", event_time=time_for(1),
                sequence_number=1, source="feed", execution_run_id="run_a",
                stream_epoch=1)
    bad_payloads = [
        {"price": 0.0}, {"price": -1.0}, {"price": "100"},
        {"price": True}, {}, {"price": float("nan")},
        {"price": 100.0, "extra": 1},
    ]
    for payload in bad_payloads:
        with pytest.raises(InvalidEvent):
            make_event(payload=payload, **base)
    bar_base = dict(base, event_type=RuntimeEventType.BAR_CLOSED)
    bad_bars = [
        {"bar": {"open": 100.0, "high": 99.0, "low": 98.0, "close": 99.5, "volume": 1}},   # high < open
        {"bar": {"open": 100.0, "high": 101.0, "low": 100.5, "close": 99.5, "volume": 1}}, # low > close
        {"bar": {"open": 100.0, "high": 101.0, "low": 101.5, "close": 100.5, "volume": 1}},# low > high
        {"bar": {"open": -1.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1}},  # цена <= 0
        {"bar": {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": -1}},
        {"bar": {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5}},              # нет volume
        {"bar": {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
                 "volume": 1, "typo": 2}},
    ]
    for payload in bad_bars:
        with pytest.raises(InvalidEvent):
            make_event(payload=payload, **bar_base)


def test_invalid_envelope_fields_rejected():
    from strategy_runtime import make_event
    good = dict(event_id="evt-x", event_type=RuntimeEventType.MARKET_DATA_UPDATE,
                instrument_id="sber", event_time=time_for(1),
                sequence_number=1, payload={"price": 100.0},
                source="feed", execution_run_id="run_a", stream_epoch=1)
    # sequence_number
    for bad_seq in (0, -1, True, 1.5, "2"):
        with pytest.raises(InvalidEvent):
            make_event(**dict(good, sequence_number=bad_seq))
    # event_time
    for bad_time in ("2026-01-02 10:00:00", "2026-13-01T00:00:00Z", 42):
        with pytest.raises(InvalidEvent):
            make_event(**dict(good, event_time=bad_time))
    # execution_run_id (корректировка H.3.1: проверяемая привязка)
    for bad_run in ("RUN_A", "run a", "", 7, None):
        with pytest.raises(InvalidEvent):
            make_event(**dict(good, execution_run_id=bad_run))
    # stream_epoch (корректировка H.3.1: целое >= 1, bool запрещён)
    for bad_epoch in (0, -1, True, 1.5, "2", None):
        with pytest.raises(InvalidEvent):
            make_event(**dict(good, stream_epoch=bad_epoch))
    # неизвестный ключ верхнего уровня
    from strategy_runtime import RuntimeEvent
    with pytest.raises(InvalidEvent):
        RuntimeEvent.from_mapping(dict(good, unexpected="x"))
    # отсутствие обязательного ключа верхнего уровня
    for key in ("event_id", "event_type", "instrument_id", "event_time",
                "sequence_number", "payload", "source",
                "execution_run_id", "stream_epoch"):
        broken = dict(good)
        broken.pop(key)
        with pytest.raises(InvalidEvent):
            RuntimeEvent.from_mapping(broken)
    # payload не отображение
    with pytest.raises(InvalidEvent):
        make_event(**dict(good, payload=[1, 2, 3]))


def test_event_payload_frozen(active_instance):
    event = canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0})
    with pytest.raises((TypeError, AttributeError)):
        event.payload["price"] = 1.0
    with pytest.raises(Exception):
        event.event_id = "mutated"
    active_instance.process_event(event)
    assert active_instance.state_payload()["last_price"] == 100.0


# --- политика повторной доставки -------------------------------------------------

def test_redelivery_after_rejection_is_allowed(active_instance):
    """Отклонённое событие НЕ помечается обработанным: после отказа
    корректное событие принимается, повторная доставка допускается."""
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    with pytest.raises(OutOfOrderEvent):
        instance.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 105.0}, event_id="evt-jump"))
    instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}))
    assert instance.state_payload()["events_processed"] == 2
    assert "evt-jump" not in instance.state_payload()["processed_event_ids"]


def test_block_failure_leaves_state_unchanged(
        manager, definition, profile, passport, specification_registry):
    """Ошибка блока — транзакционный отказ: состояние не меняется,
    событие не помечается обработанным, экземпляр остаётся ACTIVE."""
    from dataclasses import replace as dc_replace
    from strategy_runtime import BlockExecutionError, ExecutiveBlockRegistry
    from runtime_test_blocks.technical import (
        CONST_OUTPUT_EXECUTOR,
        LAST_PRICE_DELTA_EXECUTOR,
        LINEAR_COUNTER_EXECUTOR,
    )

    def broken_execute(context):
        raise ValueError("broken executor")

    registry = ExecutiveBlockRegistry()
    registry.register(
        dc_replace(CONST_OUTPUT_EXECUTOR, execute=broken_execute),
        specification_registry=specification_registry)
    registry.register(LINEAR_COUNTER_EXECUTOR,
                      specification_registry=specification_registry)
    registry.register(LAST_PRICE_DELTA_EXECUTOR,
                      specification_registry=specification_registry)
    instance = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=registry,
        instrument_id="sber", execution_run_id="run_a")
    instance.initialize()
    instance.start()

    fingerprint = _state_fingerprint(instance)
    with pytest.raises(BlockExecutionError) as excinfo:
        instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    assert "const_value" in str(excinfo.value)
    assert _state_fingerprint(instance) == fingerprint
    assert instance.lifecycle_status is LifecycleStatus.ACTIVE
    assert instance.state_payload()["events_processed"] == 0

    # Устранение причины (рабочая реализация) + повторная доставка
    # ТОГО ЖЕ event_id — событие принимается (оно не было помечено
    # обработанным). Экземпляр пере-инициализируется с исправленным
    # реестром: initialize() переразрешает исполнителей. После reset
    # поток сменён (epoch 2) — событие доставляется в новом потоке.
    registry._executors[("test_const_output", "1.0.0")] = CONST_OUTPUT_EXECUTOR
    instance.reset()
    instance.initialize()
    instance.start()
    result = instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                                    {"price": 100.0}, stream_epoch=2))
    assert result.block_outputs["const_value"] == {"value": 3.5}
    assert instance.state_payload()["events_processed"] == 1


# --- RESET_REQUESTED ---------------------------------------------------------------

def test_reset_requested_event_performs_controlled_reset(active_instance):
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    version_before = instance.state_version
    epoch_before = instance.state_payload()["event_stream_epoch"]
    assert epoch_before == 1
    result = instance.process_event(canonical_event(
        2, RuntimeEventType.RESET_REQUESTED, {}, event_id="evt-reset"))
    assert result.kind == "reset"
    # Сброс завершает старый поток и начинает новый (epoch 2).
    assert result.stream_epoch == 2
    assert instance.lifecycle_status is LifecycleStatus.RESET
    assert instance.state_version == version_before + 1
    assert instance.state_payload()["event_stream_epoch"] == 2
    assert instance.state_payload()["events_processed"] == 0
    assert instance.state_payload()["processed_event_ids"] == []
    # Append-only журнал (финальная корректировка H.3.1): история
    # ранее успешно обработанных событий СОХРАНЯЕТСЯ, запись сброса
    # ДОБАВЛЕНА В КОНЕЦ журнала (не заменяет предыдущие записи).
    trace = instance.execution_trace()
    assert len(trace) == 2  # запись события 1 + запись сброса
    assert trace[0]["kind"] == "event"
    assert trace[0]["event_id"] == "evt-0001"
    assert trace[1]["kind"] == "reset"
    assert trace[1]["trigger"] == "event"
    assert trace[1]["event_id"] == "evt-reset"
    assert trace[1]["sequence_number"] == 2
    assert trace[1]["stream_epoch_after"] == 2
    assert trace[-1]["kind"] == "reset"  # запись сброса — последняя
    # После сброса обработка запрещена до повторной инициализации
    # (в том числе события НОВОГО потока).
    with pytest.raises(Exception):
        instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                               {"price": 100.0}, stream_epoch=2))
    instance.initialize()
    instance.start()
    # Продолжение потока после сброса: последовательность
    # перезапускается с 1 ВНУТРИ нового потока (epoch 2).
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                           {"price": 100.0}, stream_epoch=2))
    assert instance.state_payload()["events_processed"] == 1
    assert instance.state_payload()["blocks"]["counter"] == {"count": 1}
    # Журнал продолжен записью события нового потока (append-only,
    # финальная корректировка H.3.1: initialize() журнал не очищает).
    trace = instance.execution_trace()
    assert [entry["kind"] for entry in trace] == \
        ["event", "reset", "event"]
    assert trace[2]["stream_epoch"] == 2


def test_reset_requested_preserves_trace_history_and_appends_reset_record(
        active_instance):
    """Финальная корректировка H.3.1 (требования 1-2 и 5 ТЗ):
    RESET_REQUESTED НЕ заменяет журнал исполнения.

    После НЕСКОЛЬКИХ успешно обработанных событий:
      * все предыдущие записи событий сохраняются ПОБИТОВО;
      * запись сброса (trigger="event") — последняя запись журнала;
      * после initialize()+start() журнал продолжается записью события
        нового потока (тот же append-only журнал).
    """
    instance = active_instance
    instance.process_event(
        canonical_event(1, RuntimeEventType.SESSION_STARTED, {}))
    instance.process_event(
        canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE,
                        {"price": 100.0}))
    instance.process_event(
        canonical_event(3, RuntimeEventType.BAR_CLOSED, {"bar": BAR_1}))
    history = instance.execution_trace()
    assert len(history) == 3
    assert [entry["kind"] for entry in history] == ["event"] * 3
    result = instance.process_event(canonical_event(
        4, RuntimeEventType.RESET_REQUESTED, {}, event_id="evt-reset-final"))
    assert result.kind == "reset"
    trace = instance.execution_trace()
    # История сохранена (записи 1-3 неизменны, порядок прежний).
    assert len(trace) == 4
    for index, record in enumerate(history):
        assert trace[index] == record
    # Запись сброса — последняя запись журнала.
    assert [entry["kind"] for entry in trace] == \
        ["event", "event", "event", "reset"]
    reset_record = trace[-1]
    assert reset_record["trigger"] == "event"
    assert reset_record["event_id"] == "evt-reset-final"
    assert reset_record["sequence_number"] == 4
    assert reset_record["state_version_after"] == 5  # 1 + 3 события + reset
    assert reset_record["stream_epoch_after"] == 2
    # Продолжение после сброса: тот же журнал дополняется записью
    # события нового потока (инициализация журнал не очищает).
    instance.initialize()
    instance.start()
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                           {"price": 105.0}, stream_epoch=2))
    trace = instance.execution_trace()
    assert len(trace) == 5
    assert [entry["kind"] for entry in trace] == \
        ["event", "event", "event", "reset", "event"]
    assert trace[-1]["sequence_number"] == 1
    assert trace[-1]["stream_epoch"] == 2


def test_duplicate_reset_requested_rejected_no_bypass(active_instance):
    """Повторная доставка RESET_REQUESTED не проходит ни в какой форме
    (корректировка H.3.1): состояние и статус не меняются дважды."""
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    reset_event = canonical_event(2, RuntimeEventType.RESET_REQUESTED,
                                  {}, event_id="evt-reset-dup")
    result = instance.process_event(reset_event)
    assert result.kind == "reset"
    assert instance.lifecycle_status is LifecycleStatus.RESET
    version_after_reset = instance.state_version
    # (а) повтор ТОГО ЖЕ RESET_REQUESTED в статусе RESET — отказ
    # жизненного цикла (обработка только в ACTIVE).
    with pytest.raises(InvalidLifecycleTransition):
        instance.process_event(reset_event)
    assert instance.lifecycle_status is LifecycleStatus.RESET
    assert instance.state_version == version_after_reset
    # (б) после повторной инициализации и активации тот же
    # RESET_REQUESTED принадлежит УСТАРЕВШЕМУ потоку (epoch 1) и
    # отклоняется по stream_epoch — «обход» через повторную доставку
    # невозможен.
    instance.initialize()
    instance.start()
    with pytest.raises(OutOfOrderEvent):
        instance.process_event(reset_event)
    assert instance.lifecycle_status is LifecycleStatus.ACTIVE
    assert instance.state_payload()["event_stream_epoch"] == 2
    assert instance.state_payload()["events_processed"] == 0
    # Новый RESET_REQUESTED (новый event_id, текущий поток) работает:
    result = instance.process_event(canonical_event(
        1, RuntimeEventType.RESET_REQUESTED, {}, event_id="evt-reset-2",
        stream_epoch=2))
    assert result.kind == "reset"
    assert result.stream_epoch == 3
    assert instance.state_payload()["event_stream_epoch"] == 3


def test_stale_and_future_stream_events_rejected(active_instance):
    """Событие опережающего потока отклоняется (OutOfOrderEvent),
    состояние не меняется; событие устаревшего потока после сброса
    тоже отклоняется (корректировка H.3.1). Событие с некорректным
    stream_epoch (0, bool, не int) не проходит даже контракт события
    (InvalidEvent — покрыто test_invalid_envelope_fields_rejected)."""
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                           {"price": 100.0}, stream_epoch=1))
    fingerprint = _state_fingerprint(instance)
    with pytest.raises(OutOfOrderEvent):
        instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE,
                                               {"price": 101.0}, stream_epoch=2,
                                               event_id="evt-future-epoch"))
    assert _state_fingerprint(instance) == fingerprint
    # Устаревший поток после сброса: epoch 1 против текущего 2.
    instance.process_event(canonical_event(2, RuntimeEventType.RESET_REQUESTED,
                                           {}, event_id="evt-reset-stale"))
    instance.initialize()
    instance.start()
    fingerprint = _state_fingerprint(instance)
    with pytest.raises(OutOfOrderEvent):
        instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                               {"price": 102.0}, stream_epoch=1,
                                               event_id="evt-stale-after-reset"))
    assert _state_fingerprint(instance) == fingerprint


# --- привязка события к execution run (корректировка H.3.1) -----------------------

def test_foreign_execution_run_rejected_same_instrument(active_instance):
    """Событие ЧУЖОГО execution run не принимается даже при совпадающем
    instrument_id: controlled отказ без изменения state/trace/version."""
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    fingerprint = _state_fingerprint(instance)
    trace_before = instance.execution_trace()
    with pytest.raises(ExecutionRunMismatch):
        instance.process_event(canonical_event(
            2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0},
            execution_run_id="run_b", event_id="evt-foreign-run"))
    assert _state_fingerprint(instance) == fingerprint
    assert instance.execution_trace() == trace_before
    assert instance.state_payload()["events_processed"] == 1
    # Своё событие принимается (контроль, что отказ — не «поломка»).
    instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}))
    assert instance.state_payload()["events_processed"] == 2

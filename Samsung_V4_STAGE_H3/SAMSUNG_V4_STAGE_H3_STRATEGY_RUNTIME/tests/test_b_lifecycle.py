# tests/test_b_lifecycle.py
# SAMSUNG V4 — STAGE H.3. Жизненный цикл Runtime Instance (ТЗ H.3 §5, §15).
#
# Проверяются РЕАЛЬНЫЕ переходы статусов и эффекты на состояние:
#   * все ДОПУСТИМЫЕ переходы таблицы LIFECYCLE_TRANSITIONS;
#   * все ЗАПРЕЩЁННЫЕ переходы — InvalidLifecycleTransition;
#   * повторные операции — контролируемая ошибка, статус не меняется;
#   * fail сохраняет состояние для диагностики; reset его очищает;
#   * state_version монотонна.

import pytest

from strategy_runtime import (
    InvalidLifecycleTransition,
    LifecycleStatus,
    OutOfOrderEvent,
    allowed_operations,
    transition,
)
from strategy_runtime.events import RuntimeEventType
from strategy_runtime.lifecycle import (
    LIFECYCLE_TRANSITIONS,
    OP_COMPLETE,
    OP_FAIL,
    OP_INITIALIZE,
    OP_PAUSE,
    OP_RESET,
    OP_RESUME,
    OP_START,
)

from tests_helpers import canonical_event


# --- все допустимые переходы (на уровне таблицы и экземпляра) ---------------

def test_all_allowed_transitions_in_table():
    expected = {
        (LifecycleStatus.CREATED, OP_INITIALIZE): LifecycleStatus.INITIALIZED,
        (LifecycleStatus.RESET, OP_INITIALIZE): LifecycleStatus.INITIALIZED,
        (LifecycleStatus.INITIALIZED, OP_START): LifecycleStatus.ACTIVE,
        (LifecycleStatus.ACTIVE, OP_PAUSE): LifecycleStatus.PAUSED,
        (LifecycleStatus.PAUSED, OP_RESUME): LifecycleStatus.ACTIVE,
        (LifecycleStatus.ACTIVE, OP_COMPLETE): LifecycleStatus.COMPLETED,
        (LifecycleStatus.PAUSED, OP_COMPLETE): LifecycleStatus.COMPLETED,
        (LifecycleStatus.INITIALIZED, OP_FAIL): LifecycleStatus.FAILED,
        (LifecycleStatus.ACTIVE, OP_FAIL): LifecycleStatus.FAILED,
        (LifecycleStatus.PAUSED, OP_FAIL): LifecycleStatus.FAILED,
        (LifecycleStatus.INITIALIZED, OP_RESET): LifecycleStatus.RESET,
        (LifecycleStatus.ACTIVE, OP_RESET): LifecycleStatus.RESET,
        (LifecycleStatus.PAUSED, OP_RESET): LifecycleStatus.RESET,
        (LifecycleStatus.COMPLETED, OP_RESET): LifecycleStatus.RESET,
        (LifecycleStatus.FAILED, OP_RESET): LifecycleStatus.RESET,
    }
    assert LIFECYCLE_TRANSITIONS == expected


def test_full_active_cycle_with_state_version_continuity(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instance = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    assert instance.lifecycle_status is LifecycleStatus.CREATED
    instance.initialize()
    assert instance.lifecycle_status is LifecycleStatus.INITIALIZED
    assert instance.state_version == 1
    instance.start()
    assert instance.lifecycle_status is LifecycleStatus.ACTIVE
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 10.0}))
    assert instance.state_version == 2
    instance.pause()
    assert instance.lifecycle_status is LifecycleStatus.PAUSED
    with pytest.raises(InvalidLifecycleTransition):
        instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 11.0}))
    instance.resume()
    assert instance.lifecycle_status is LifecycleStatus.ACTIVE
    instance.process_event(canonical_event(2, RuntimeEventType.BAR_CLOSED, {"bar": {"open": 10.0, "high": 10.5, "low": 9.5, "close": 10.2, "volume": 3}}))
    assert instance.state_version == 3
    instance.complete()
    assert instance.lifecycle_status is LifecycleStatus.COMPLETED
    with pytest.raises(InvalidLifecycleTransition):
        instance.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 12.0}))


def test_reset_status_and_reinitialization(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instance = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    instance.initialize()
    instance.start()
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 10.0}))
    events_before = instance.state_payload()["events_processed"]
    assert events_before == 1
    assert instance.state_payload()["event_stream_epoch"] == 1
    instance.reset()
    assert instance.lifecycle_status is LifecycleStatus.RESET
    # state_version продолжается монотонно (+1): init=1, событие=2,
    # reset=3. Накопленное состояние потеряно. Поток событий сменён:
    # epoch 1 -> 2 (корректировка H.3.1).
    assert instance.state_version == 3
    assert instance.state_payload()["events_processed"] == 0
    assert instance.state_payload()["event_stream_epoch"] == 2
    assert instance.state_payload()["last_event"] is None
    assert instance.state_payload()["processed_event_ids"] == []
    # Append-only журнал (финальная корректировка H.3.1): история
    # ранее успешно обработанных событий СОХРАНЯЕТСЯ, запись сброса
    # ДОБАВЛЕНА В КОНЕЦ журнала (не заменяет предыдущие записи).
    trace = instance.execution_trace()
    assert len(trace) == 2  # запись события 1 + запись сброса
    assert trace[0]["kind"] == "event"
    assert trace[0]["event_id"] == "evt-0001"
    assert trace[0]["sequence_number"] == 1
    assert trace[0]["stream_epoch"] == 1
    assert trace[1]["kind"] == "reset"
    assert trace[1]["trigger"] == "api"
    assert trace[1]["stream_epoch_after"] == 2
    assert trace[-1]["kind"] == "reset"  # запись сброса — последняя
    instance.initialize()  # RESET -> INITIALIZED (поток сохраняется: 2)
    assert instance.lifecycle_status is LifecycleStatus.INITIALIZED
    assert instance.state_version == 4
    assert instance.state_payload()["event_stream_epoch"] == 2
    # Новая последовательность событий начинается с 1 ВНУТРИ нового
    # потока (курсор сброшен, поток — epoch 2).
    instance.start()
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                           {"price": 10.0}, stream_epoch=2))
    assert instance.state_version == 5
    assert instance.state_payload()["events_processed"] == 1
    # Журнал переживает initialize() (append-only, финальная
    # корректировка H.3.1) и продолжается записью события НОВОГО
    # потока в конце того же журнала.
    trace = instance.execution_trace()
    assert len(trace) == 3
    assert [entry["kind"] for entry in trace] == \
        ["event", "reset", "event"]
    assert trace[2]["sequence_number"] == 1
    assert trace[2]["stream_epoch"] == 2
    # Событие СТАРОГО потока (epoch 1) больше не принимается даже с
    # «правильным» sequence_number — неоднозначность исключена.
    with pytest.raises(OutOfOrderEvent):
        instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE,
                                               {"price": 11.0}, stream_epoch=1))
    assert instance.state_payload()["events_processed"] == 1


def test_api_reset_preserves_trace_history_and_appends_reset_record(
        active_instance):
    """Финальная корректировка H.3.1 (требования 1-2 и 5 ТЗ): API
    reset() НЕ заменяет журнал исполнения.

    После НЕСКОЛЬКИХ успешно обработанных событий:
      * все предыдущие записи событий сохраняются ПОБИТОВО;
      * запись сброса добавлена В КОНЕЦ журнала (последняя запись);
      * журнал переживает initialize() и продолжается записью события
        нового потока (тот же append-only журнал).
    """
    instance = active_instance
    instance.process_event(
        canonical_event(1, RuntimeEventType.SESSION_STARTED, {}))
    instance.process_event(
        canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE,
                        {"price": 100.0}))
    instance.process_event(
        canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE,
                        {"price": 101.0}))
    history = instance.execution_trace()
    assert len(history) == 3
    assert [entry["kind"] for entry in history] == ["event"] * 3
    instance.reset()
    trace = instance.execution_trace()
    # История сохранена (записи 1-3 неизменны, порядок прежний).
    assert len(trace) == 4
    for index, record in enumerate(history):
        assert trace[index] == record
    # Запись сброса — последняя запись журнала.
    assert [entry["kind"] for entry in trace] == \
        ["event", "event", "event", "reset"]
    reset_record = trace[-1]
    assert reset_record["trigger"] == "api"
    assert reset_record["state_version_after"] == 5  # 1 + 3 события + reset
    assert reset_record["stream_epoch_after"] == 2
    # Журнал переживает повторную инициализацию (очистки нет).
    instance.initialize()
    instance.start()
    assert len(instance.execution_trace()) == 4
    assert instance.execution_trace()[-1]["kind"] == "reset"
    # Первое событие нового потока добавлено В КОНЕЦ того же журнала.
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                           {"price": 102.0}, stream_epoch=2))
    trace = instance.execution_trace()
    assert len(trace) == 5
    assert [entry["kind"] for entry in trace] == \
        ["event", "event", "event", "reset", "event"]
    assert trace[-1]["sequence_number"] == 1
    assert trace[-1]["stream_epoch"] == 2


def test_execution_trace_returns_deeply_immutable_journal(active_instance):
    """Финальная корректировка H.3.1 (требования 3-4 ТЗ): неизменяемость
    возвращаемого execution_trace().

    Повторное получение журнала (и любое ранее выданное представление)
    не позволяет изменить внутренний журнал: кортеж и каждая запись
    (включая вложенные block_outputs) заморожены — попытки записи
    отклоняются TypeError; после сброса ранее выданное представление
    остаётся прежним (append-only).
    """
    instance = active_instance
    instance.process_event(
        canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                        {"price": 100.0}))
    trace = instance.execution_trace()
    assert len(trace) == 1
    # Замена элемента кортежа невозможна (tuple).
    with pytest.raises(TypeError):
        trace[0] = {}  # type: ignore[index]
    # Мутация записи невозможна (замороженный mapping).
    with pytest.raises(TypeError):
        trace[0]["kind"] = "hacked"
    # Мутация вложенного содержимого невозможна (глубокая заморозка).
    with pytest.raises(TypeError):
        trace[0]["block_outputs"]["counter"] = {"count": 999}
    # Повторное получение — то же неизменяемое содержимое; попытки
    # мутации не влияют на внутренний журнал.
    again = instance.execution_trace()
    with pytest.raises(TypeError):
        again[0]["event_id"] = "mutated"
    assert instance.execution_trace() == trace
    assert instance.execution_trace()[0]["kind"] == "event"
    assert instance.execution_trace()[0]["event_id"] == "evt-0001"
    assert instance.execution_trace()[0]["block_outputs"] == \
        trace[0]["block_outputs"]
    # Ранее выданное представление не меняется при росте журнала.
    instance.reset()
    assert len(trace) == 1
    assert trace[0]["kind"] == "event"           # прежнее представление цело
    assert len(instance.execution_trace()) == 2   # журнал вырос: +запись сброса
    assert [entry["kind"]
            for entry in instance.execution_trace()] == ["event", "reset"]


def test_reset_from_completed_and_failed_restores_usability(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instance = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    instance.initialize()
    instance.start()
    instance.complete()
    instance.reset()
    assert instance.lifecycle_status is LifecycleStatus.RESET
    instance.initialize()
    instance.start()
    assert instance.lifecycle_status is LifecycleStatus.ACTIVE
    instance.fail("diagnostic failure")
    assert instance.lifecycle_status is LifecycleStatus.FAILED
    assert instance.fail_reason == "diagnostic failure"
    instance.reset()
    assert instance.lifecycle_status is LifecycleStatus.RESET
    instance.initialize()
    assert instance.lifecycle_status is LifecycleStatus.INITIALIZED


def test_fail_preserves_state_and_blocks_processing(active_instance):
    active_instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    state_sha_before = active_instance.state_sha256()
    trace_before = active_instance.execution_trace()
    active_instance.fail("manual diagnostic stop")
    assert active_instance.lifecycle_status is LifecycleStatus.FAILED
    assert active_instance.state_sha256() == state_sha_before
    assert active_instance.execution_trace() == trace_before
    with pytest.raises(InvalidLifecycleTransition):
        active_instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}))
    with pytest.raises(InvalidLifecycleTransition):
        active_instance.start()
    assert active_instance.lifecycle_status is LifecycleStatus.FAILED


def test_all_forbidden_transitions_rejected():
    """Каждая пара (статус, операция) вне таблицы — контролируемая ошибка."""
    statuses = list(LifecycleStatus)
    operations = (OP_INITIALIZE, OP_START, OP_PAUSE, OP_RESUME,
                  OP_COMPLETE, OP_FAIL, OP_RESET)
    checked = 0
    for status in statuses:
        for operation in operations:
            if (status, operation) in LIFECYCLE_TRANSITIONS:
                assert transition(status, operation) is \
                    LIFECYCLE_TRANSITIONS[(status, operation)]
                continue
            with pytest.raises(InvalidLifecycleTransition) as excinfo:
                transition(status, operation)
            message = str(excinfo.value)
            assert status.value in message and operation in message
            checked += 1
    assert checked == len(statuses) * len(operations) - len(LIFECYCLE_TRANSITIONS)


def test_repeated_operations_rejected_state_unchanged(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instance = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    instance.initialize()
    sha_after_init = instance.state_sha256()
    with pytest.raises(InvalidLifecycleTransition):
        instance.initialize()  # повторная инициализация INITIALIZED запрещена
    assert instance.lifecycle_status is LifecycleStatus.INITIALIZED
    assert instance.state_sha256() == sha_after_init
    instance.start()
    with pytest.raises(InvalidLifecycleTransition):
        instance.start()  # повторный start запрещён
    assert instance.lifecycle_status is LifecycleStatus.ACTIVE
    instance.pause()
    with pytest.raises(InvalidLifecycleTransition):
        instance.pause()  # повторная пауза запрещена
    assert instance.lifecycle_status is LifecycleStatus.PAUSED
    instance.resume()
    assert instance.lifecycle_status is LifecycleStatus.ACTIVE
    with pytest.raises(InvalidLifecycleTransition):
        instance.resume()  # resume из ACTIVE запрещён
    assert instance.lifecycle_status is LifecycleStatus.ACTIVE
    instance.complete()
    with pytest.raises(InvalidLifecycleTransition):
        instance.complete()  # повторное complete запрещено
    with pytest.raises(InvalidLifecycleTransition):
        instance.start()
    assert instance.lifecycle_status is LifecycleStatus.COMPLETED


def test_snapshot_and_processing_require_correct_status(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instance = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    with pytest.raises(InvalidLifecycleTransition):
        instance.snapshot()  # состояние ещё не создано
    with pytest.raises(InvalidLifecycleTransition):
        instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 10.0}))
    instance.initialize()
    with pytest.raises(InvalidLifecycleTransition):
        instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 10.0}))
    assert instance.lifecycle_status is LifecycleStatus.INITIALIZED


def test_allowed_operations_helper():
    assert allowed_operations(LifecycleStatus.CREATED) == (OP_INITIALIZE,)
    assert allowed_operations(LifecycleStatus.ACTIVE) == (
        OP_COMPLETE, OP_FAIL, OP_PAUSE, OP_RESET)
    assert allowed_operations(LifecycleStatus.COMPLETED) == (OP_RESET,)

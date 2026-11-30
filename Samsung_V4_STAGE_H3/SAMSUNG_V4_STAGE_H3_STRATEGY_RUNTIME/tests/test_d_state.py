# tests/test_d_state.py
# SAMSUNG V4 — STAGE H.3 (точечные корректировки H.3.1).
# Управление состоянием (ТЗ H.3 §7, §12, §15).
#
# Проверяются РЕАЛЬНЫЕ эффекты:
#   * snapshot — read-only, глубокая копия, попытки мутации отклоняются;
#   * ранее снятый snapshot не «плавает» вместе с внутренним состоянием;
#   * restore: круговой цикл, продолжение обработки после восстановления;
#   * restore отклоняет: повреждение штампа, чужую identity, чужую
#     версию формата, некорректную структуру, неизвестный/недопустимый
#     статус жизненного цикла источника (FAILED/COMPLETED/RESET/CREATED
#     НЕ восстанавливаются — обход терминальных статусов невозможен,
#     корректировка H.3.1);
#   * restore НЕ изменяет lifecycle_status экземпляра (никаких неявных
#     переходов) и выполняется только в подготовленный INITIALIZED;
#   * усиленная целостность состояния (корректировка H.3.1):
#     обязательные состояния stateful-блоков, обязательные поля,
#     согласованность events_processed/processed_event_ids/last_event,
#     дубликаты event_id до frozenset, типы и диапазоны полей —
#     контролируемый StateIntegrityError, никогда KeyError/TypeError;
#   * восстановленный курсор дубликатов работает (повтор event_id
#     отклоняется и после restore);
#   * persistence-адаптер: write-once, атомарность, отказ повреждённого
#     файла.

import json
import os

import pytest

from validators.persistence import stamp_document

from strategy_runtime import (
    DuplicateEvent,
    InvalidLifecycleTransition,
    LifecycleStatus,
    OutOfOrderEvent,
    RuntimeEventType,
    SnapshotStore,
    StateIntegrityError,
    StateVersionMismatch,
)

from tests_helpers import BAR_1, canonical_event


def _drive_two_events(instance):
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    instance.process_event(canonical_event(2, RuntimeEventType.BAR_CLOSED, {"bar": BAR_1}))


def _restamped_state(snapshot, mutate):
    """Копия конверта с изменённым state и ПЕРЕСЧИТАННЫМ штампом.

    Корректировка H.3.1 (ТЗ п. 2): для структурных тестов допускается
    пересчитывать content_sha256 — проверяется именно структурная и
    семантическая целостность, а не только контрольная сумма.
    """
    envelope = dict(jsonable(snapshot))
    state = dict(envelope["state"])
    mutate(state)
    envelope["state"] = state
    return stamp_document(envelope)


# --- snapshot -----------------------------------------------------------------

def test_snapshot_readonly_and_isolated(active_instance):
    instance = active_instance
    _drive_two_events(instance)
    snapshot = instance.snapshot()
    # Конверт заморожен: попытка записи отклоняется на любом уровне.
    with pytest.raises((TypeError, AttributeError)):
        snapshot["state_version"] = 999
    with pytest.raises((TypeError, AttributeError)):
        snapshot["state"]["state_version"] = 999
    # Snapshot — независимая копия: новое событие не меняет ранее
    # снятый snapshot.
    version_at_snapshot = snapshot["state"]["state_version"]
    instance.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 102.0}))
    assert snapshot["state"]["state_version"] == version_at_snapshot
    assert instance.state_version == version_at_snapshot + 1
    # Два snapshot-вызова — независимые объекты, одинаковый канон.
    snapshot_a = instance.snapshot()
    snapshot_b = instance.snapshot()
    assert json.dumps(jsonable(snapshot_a), sort_keys=True) == \
        json.dumps(jsonable(snapshot_b), sort_keys=True)


from validators.immutability import jsonable_copy as jsonable


def test_snapshot_envelope_structure(active_instance):
    _drive_two_events(active_instance)
    snapshot = jsonable(active_instance.snapshot())
    assert set(snapshot) == {"snapshot_schema_version", "stage", "identity",
                             "lifecycle_status", "state", "content_sha256"}
    assert snapshot["snapshot_schema_version"] == "runtime_snapshot_v2"
    assert snapshot["stage"] == "H.3"
    assert snapshot["lifecycle_status"] == "ACTIVE"
    assert snapshot["identity"]["instrument_id"] == "sber"
    state = snapshot["state"]
    assert state["schema_version"] == "runtime_state_v2"
    assert state["state_version"] == 3
    assert state["event_stream_epoch"] == 1
    assert state["events_processed"] == 2
    assert state["last_event"]["event_id"] == "evt-0002"
    assert state["blocks"]["counter"] == {"count": 2}
    assert state["processed_event_ids"] == ["evt-0001", "evt-0002"]
    # runtime_instance_id НЕ входит в state payload (ТЗ §9: случайные
    # идентификаторы не влияют на стратегическое вычисление).
    assert "runtime_instance_id" not in json.dumps(state)


def test_state_payload_is_readonly(active_instance):
    payload = active_instance.state_payload()
    with pytest.raises((TypeError, AttributeError)):
        payload["state_version"] = 999
    with pytest.raises((TypeError, AttributeError)):
        payload["blocks"]["counter"]["count"] = 999


# --- restore -------------------------------------------------------------------

def _make_restorable_pair(manager, definition, profile, passport,
                          specification_registry, executive_registry):
    source = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    source.initialize()
    source.start()
    _drive_two_events(source)
    snapshot = source.snapshot()          # статус источника: ACTIVE
    source.complete()
    manager.terminate(source.runtime_instance_id)
    # Восстановление = ПОВТОРНОЕ СОЗДАНИЕ экземпляра с ТОЙ ЖЕ явной
    # identity (контролируемое восстановление после перезапуска):
    # identity snapshot обязана совпасть с identity экземпляра.
    target = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a",
        runtime_instance_id=source.runtime_instance_id)
    target.initialize()                    # заранее подготовленный экземпляр
    return source, target, snapshot


def test_restore_roundtrip_continues_cursor(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    # Штатное восстановление ACTIVE snapshot в подготовленный экземпляр
    # (корректировка H.3.1: restore НЕ меняет lifecycle_status).
    version = target.restore_snapshot(snapshot)
    assert target.lifecycle_status is LifecycleStatus.INITIALIZED
    assert version == 3
    assert target.state_sha256() == source.state_sha256()
    assert target.state_payload()["events_processed"] == 2
    assert target.state_payload()["event_stream_epoch"] == 1
    target.start()
    # Курсор восстановлен: следующая последовательность — 3. Дубликат
    # старого event_id отклоняется и после восстановления (политика
    # дубликатов проверяется ДО проверки последовательности).
    with pytest.raises(DuplicateEvent):
        target.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    result = target.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.5}))
    assert result.sequence_number == 3
    assert target.state_payload()["blocks"]["counter"] == {"count": 3}


def test_restore_does_not_change_lifecycle_status_implicitly(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """restore НИКОГДА не активирует экземпляр (никаких неявных
    переходов, корректировка H.3.1): обработка событий в INITIALIZED
    по-прежнему запрещена до явного start()."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    target.restore_snapshot(snapshot)
    assert target.lifecycle_status is LifecycleStatus.INITIALIZED
    with pytest.raises(InvalidLifecycleTransition):
        target.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE,
                                             {"price": 103.0}))
    assert target.state_payload()["events_processed"] == 2  # курсор цел
    target.start()
    target.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE,
                                         {"price": 103.0}))
    assert target.state_payload()["events_processed"] == 3


def test_restore_preserves_append_only_journal(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Финальная корректировка H.3.1: restore НЕ очищает журнал.

    В штатном потоке подготовки журнал цели пуст по построению
    (restore направлен в заранее подготовленный INITIALIZED-экземпляр).
    Если экземпляр до restore прошёл цикл сброса, его append-only
    журнал СОХРАНЯЕТСЯ (запись сброса не удаляется) и продолжается
    записями восстановленного исполнения. stream_epoch записи события —
    поток ВОССТАНОВЛЕННОГО состояния (epoch 1 snapshot); запись сброса
    в журнале относится к прежнему потоку цели: append-only журнал
    отражает всё исполнение ДАННОГО объекта.
    """
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    # Цель проходит цикл сброса ДО восстановления: журнал содержит
    # запись сброса (append-only).
    target.reset()
    assert [entry["kind"] for entry in target.execution_trace()] == ["reset"]
    target.initialize()
    # initialize() из RESET журнал не очищает.
    assert [entry["kind"] for entry in target.execution_trace()] == ["reset"]
    target.restore_snapshot(snapshot)
    # restore журнал не очищает: запись сброса сохранена.
    assert [entry["kind"] for entry in target.execution_trace()] == ["reset"]
    assert len(target.execution_trace()) == 1
    target.start()
    result = target.process_event(canonical_event(
        3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.5}))
    assert result.sequence_number == 3
    trace = target.execution_trace()
    assert [entry["kind"] for entry in trace] == ["reset", "event"]
    assert trace[-1]["sequence_number"] == 3
    assert trace[-1]["stream_epoch"] == 1


def test_restore_rejects_foreign_identity(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = dict(jsonable(snapshot))
    tampered["identity"] = dict(tampered["identity"],
                                instrument_id="gazp")
    # Штамп пересчитан: проверка ДОЛЖНА отклонить именно несовпадение
    # identity (восстановление чужого состояния).
    tampered = stamp_document(tampered)
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert "identity" in str(excinfo.value)


def test_restore_rejects_corrupted_stamp(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = dict(jsonable(snapshot))
    state = dict(tampered["state"])
    state["last_price"] = 999.0  # содержимое изменено, штамп не пересчитан
    tampered["state"] = state
    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(tampered)


def test_restore_rejects_unknown_state_schema(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = dict(jsonable(snapshot))
    state = dict(tampered["state"])
    state["schema_version"] = "runtime_state_v99"
    tampered["state"] = state
    # Штамп пересчитан: несовместимая версия формата состояния
    # отклоняется отдельной ошибкой StateVersionMismatch.
    tampered = stamp_document(tampered)
    with pytest.raises(StateVersionMismatch):
        target.restore_snapshot(tampered)


def test_restore_rejects_unknown_snapshot_schema(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = dict(jsonable(snapshot))
    tampered["snapshot_schema_version"] = "runtime_snapshot_v0"
    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(tampered)


def test_restore_rejects_broken_structure(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)

    def restamped(mutate):
        envelope = dict(jsonable(snapshot))
        mutate(envelope)
        return stamp_document(envelope)

    # отсутствует ключ состояния (структура конверта неполная)
    def drop_blocks(envelope):
        state = dict(envelope["state"])
        state.pop("blocks")
        envelope["state"] = state

    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(restamped(drop_blocks))

    # block state неизвестного экземпляра (не совпадает с definition)
    def add_ghost_block(envelope):
        state = dict(envelope["state"])
        state["blocks"] = dict(state["blocks"], ghost_block={"x": 1})
        envelope["state"] = state

    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(restamped(add_ghost_block))

    # некорректная state_version
    def zero_version(envelope):
        state = dict(envelope["state"])
        state["state_version"] = 0
        envelope["state"] = state

    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(restamped(zero_version))


# --- политика восстановления по lifecycle_status (корректировка H.3.1) -------

def _prepared_target(manager, definition, profile, passport,
                     specification_registry, executive_registry,
                     runtime_instance_id):
    target = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a",
        runtime_instance_id=runtime_instance_id)
    target.initialize()
    return target


def test_restore_rejects_failed_snapshot_and_does_not_bypass(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """ТЗ корректировки H.3.1 (п. 1): FAILED snapshot НЕ позволяет
    восстановить экземпляр и продолжить исполнение в обход FAILED.
    Проверяется попытка восстановления FAILED snapshot в INITIALIZED
    экземпляр с последующим запуском: восстановление отклоняется,
    экземпляр продолжает работу на СОБСТВЕННОМ свежем состоянии,
    накопленное состояние FAILED-источника в него не попадает."""
    source = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    source.initialize()
    source.start()
    _drive_two_events(source)             # счётчик = 2, версия = 3
    source.fail("diagnostic failure")     # статус источника -> FAILED
    failed_snapshot = source.snapshot()
    assert failed_snapshot["lifecycle_status"] == "FAILED"
    assert failed_snapshot["state"]["blocks"]["counter"] == {"count": 2}
    assert failed_snapshot["state"]["state_version"] == 3
    manager.terminate(source.runtime_instance_id)  # FAILED удалим

    target = _prepared_target(manager, definition, profile, passport,
                              specification_registry, executive_registry,
                              source.runtime_instance_id)
    with pytest.raises(InvalidLifecycleTransition) as excinfo:
        target.restore_snapshot(failed_snapshot)
    assert "FAILED" in str(excinfo.value)
    # Восстановление отклонено: состояние экземпляра — СВОЁ свежее.
    assert target.lifecycle_status is LifecycleStatus.INITIALIZED
    assert target.state_version == 1
    assert target.state_payload()["blocks"]["counter"] == {"count": 0}
    assert target.state_payload()["events_processed"] == 0
    # Последующий запуск: исполнение продолжается с СОБСТВЕННОГО
    # состояния (счётчик 1 после первого события, а не 3 из snapshot).
    target.start()
    result = target.process_event(canonical_event(
        1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    assert target.state_payload()["blocks"]["counter"] == {"count": 1}
    assert target.state_version == 2
    assert target.state_payload()["events_processed"] == 1


def test_restore_rejects_completed_snapshot(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """COMPLETED — терминальный статус: продолжение исполнения из него
    в восстановленном экземпляре — обход завершения (запрещено)."""
    source = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    source.initialize()
    source.start()
    _drive_two_events(source)
    source.complete()                     # ACTIVE -> COMPLETED
    completed_snapshot = source.snapshot()
    assert completed_snapshot["lifecycle_status"] == "COMPLETED"
    manager.terminate(source.runtime_instance_id)
    target = _prepared_target(manager, definition, profile, passport,
                              specification_registry, executive_registry,
                              source.runtime_instance_id)
    with pytest.raises(InvalidLifecycleTransition) as excinfo:
        target.restore_snapshot(completed_snapshot)
    assert "COMPLETED" in str(excinfo.value)
    assert target.lifecycle_status is LifecycleStatus.INITIALIZED
    assert target.state_payload()["events_processed"] == 0


def test_restore_rejects_reset_snapshot(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """RESET snapshot не содержит накопленного исполнения — восстановить
    нечего: контролируемый отказ (сброс воспроизводится явно)."""
    source = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    source.initialize()
    source.start()
    source.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                         {"price": 100.0}))
    source.reset()                        # ACTIVE -> RESET (поток -> epoch 2)
    reset_snapshot = source.snapshot()
    assert reset_snapshot["lifecycle_status"] == "RESET"
    manager.terminate(source.runtime_instance_id)
    target = _prepared_target(manager, definition, profile, passport,
                              specification_registry, executive_registry,
                              source.runtime_instance_id)
    with pytest.raises(InvalidLifecycleTransition) as excinfo:
        target.restore_snapshot(reset_snapshot)
    assert "RESET" in str(excinfo.value)
    assert target.state_payload()["events_processed"] == 0


def test_restore_rejects_unknown_lifecycle_status_value(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Неизвестное значение lifecycle_status в конверте — строгое
    отклонение на уровне структуры (StateIntegrityError)."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = dict(jsonable(snapshot))
    tampered["lifecycle_status"] = "RUNNING"
    tampered = stamp_document(tampered)
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert "lifecycle_status" in str(excinfo.value)


def test_restore_accepts_paused_snapshot_then_explicit_start(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """PAUSED snapshot восстанавливается штатно; активация — ЯВНЫМ
    start() (INITIALIZED -> ACTIVE эквивалентен resume, неявных
    переходов нет)."""
    source = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    source.initialize()
    source.start()
    _drive_two_events(source)
    source.pause()
    paused_snapshot = source.snapshot()
    assert paused_snapshot["lifecycle_status"] == "PAUSED"
    source.complete()                     # PAUSED -> COMPLETED (для terminate)
    manager.terminate(source.runtime_instance_id)
    target = _prepared_target(manager, definition, profile, passport,
                              specification_registry, executive_registry,
                              source.runtime_instance_id)
    version = target.restore_snapshot(paused_snapshot)
    assert version == 3
    # Неявного изменения жизненного цикла нет.
    assert target.lifecycle_status is LifecycleStatus.INITIALIZED
    target.start()
    result = target.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE,
                                                  {"price": 101.5}))
    assert result.sequence_number == 3
    assert target.state_payload()["blocks"]["counter"] == {"count": 3}


def test_restore_accepts_initialized_snapshot(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """INITIALIZED snapshot (свежее состояние) восстанавливается
    штатно в подготовленный экземпляр."""
    source = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    source.initialize()
    initialized_snapshot = source.snapshot()
    assert initialized_snapshot["lifecycle_status"] == "INITIALIZED"
    manager.terminate(source.runtime_instance_id)
    target = _prepared_target(manager, definition, profile, passport,
                              specification_registry, executive_registry,
                              source.runtime_instance_id)
    assert target.restore_snapshot(initialized_snapshot) == 1
    assert target.lifecycle_status is LifecycleStatus.INITIALIZED
    target.start()
    target.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                         {"price": 100.0}))
    assert target.state_payload()["events_processed"] == 1


def test_restore_target_must_be_prepared_initialized(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Восстановление возможно ТОЛЬКО в заранее подготовленный
    INITIALIZED-экземпляр: ACTIVE/PAUSED/CREATED и RESET отклоняются."""
    source, active_target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    # ACTIVE-цель
    active_target.start()
    with pytest.raises(InvalidLifecycleTransition):
        active_target.restore_snapshot(snapshot)
    assert active_target.lifecycle_status is LifecycleStatus.ACTIVE
    # RESET-цель: единственный выход из RESET — initialize(), который
    # отбросил бы восстановленное состояние; restore в RESET запрещён.
    active_target.reset()
    assert active_target.lifecycle_status is LifecycleStatus.RESET
    with pytest.raises(InvalidLifecycleTransition) as excinfo:
        active_target.restore_snapshot(snapshot)
    assert "RESET" in str(excinfo.value)
    assert active_target.lifecycle_status is LifecycleStatus.RESET
    # После явной подготовки (initialize) восстановление работает.
    active_target.initialize()
    assert active_target.restore_snapshot(snapshot) == 3
    assert active_target.lifecycle_status is LifecycleStatus.INITIALIZED


def test_restore_does_not_accept_ordinary_dict_of_state(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Восстановление «голого» состояния (не конверта) отклоняется:
    статус цели корректен (INITIALIZED), но структура не является
    конвертом."""
    source = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    source.initialize()
    bare_state_payload = jsonable(source.state_payload())
    manager.terminate(source.runtime_instance_id)
    target = _prepared_target(manager, definition, profile, passport,
                              specification_registry, executive_registry,
                              source.runtime_instance_id)
    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(bare_state_payload)
    # Состояние осталось свежим (своим), чужая структура не принята.
    assert target.state_payload()["events_processed"] == 0


# --- усиленная целостность состояния (корректировка H.3.1) ---------------------

def test_restore_rejects_missing_stateful_block_state(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Удалено состояние ОДНОГО КОНКРЕТНОГО stateful-блока (counter):
    отсутствие состояния любого обязательного stateful-блока
    отклоняется (состав определяется Definition и зарегистрированными
    реализациями)."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = _restamped_state(
        snapshot, lambda state: state["blocks"].pop("counter"))
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert "counter" in str(excinfo.value)
    assert "stateful" in str(excinfo.value).lower()


def test_restore_rejects_state_of_stateless_block(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Состояние у stateless-блока (const_value) — нарушение схемы."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = _restamped_state(
        snapshot,
        lambda state: state["blocks"].update(const_value={"ghost": 1}))
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert "const_value" in str(excinfo.value)


def test_restore_rejects_missing_processed_event_id(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Удалён один processed_event_id: длина набора перестаёт
    соответствовать events_processed — отказ (согласованность)."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = _restamped_state(
        snapshot,
        lambda state: state["processed_event_ids"].pop(0))
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert "processed_event_ids" in str(excinfo.value)


def test_restore_rejects_changed_events_processed(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Изменено количество events_processed (2 -> 3): счётчик перестаёт
    соответствовать набору event_id — отказ (согласованность)."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = _restamped_state(
        snapshot, lambda state: state.update(events_processed=3))
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert "events_processed" in str(excinfo.value)


def test_restore_rejects_last_event_without_cursor_consistency(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """last_event изменён БЕЗ согласованного изменения курсора:
    (а) sequence_number не равен events_processed;
    (б) event_id последнего события отсутствует в processed_event_ids."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)

    def bump_sequence(state):
        state["last_event"] = dict(state["last_event"], sequence_number=7)

    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(_restamped_state(snapshot, bump_sequence))
    assert "sequence_number" in str(excinfo.value)

    def foreign_event_id(state):
        state["last_event"] = dict(state["last_event"],
                                   event_id="evt-not-in-set")

    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(_restamped_state(snapshot,
                                                 foreign_event_id))
    assert "processed_event_ids" in str(excinfo.value)

    def zero_events_with_cursor(state):
        state["events_processed"] = 0
        # last_event оставлен: events_processed == 0, но курсор есть.

    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(_restamped_state(snapshot,
                                                 zero_events_with_cursor))
    assert "согласованность" in str(excinfo.value)


@pytest.mark.parametrize("missing_key", sorted([
    "schema_version", "state_version", "event_stream_epoch",
    "events_processed", "last_event", "session_open", "last_price",
    "last_bar", "blocks", "processed_event_ids",
]))
def test_restore_rejects_missing_each_mandatory_state_field(
        missing_key, manager, definition, profile, passport,
        specification_registry, executive_registry):
    """Отсутствует КАЖДОЕ из обязательных полей state payload:
    контролируемый StateIntegrityError (не KeyError/TypeError)."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = _restamped_state(
        snapshot, lambda state: state.pop(missing_key))
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert missing_key in str(excinfo.value)
    # Состояние цели не затронуто (restore транзакционен).
    assert target.state_payload()["events_processed"] == 0


def test_restore_rejects_duplicate_processed_event_ids(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Повторяющиеся processed_event_ids отклоняются ДО преобразования
    в frozenset (корректировка H.3.1)."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = _restamped_state(
        snapshot,
        lambda state: state.update(
            processed_event_ids=["evt-0001", "evt-0001"]))
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert "повторяющиеся" in str(excinfo.value)


@pytest.mark.parametrize("bad_session_open", [1, 0, "true", None, 1.0])
def test_restore_rejects_non_bool_session_open(
        bad_session_open, manager, definition, profile, passport,
        specification_registry, executive_registry):
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = _restamped_state(
        snapshot, lambda state: state.update(session_open=bad_session_open))
    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(tampered)


@pytest.mark.parametrize("bad_price", [0.0, -1.0, "100", True, [], {}])
def test_restore_rejects_invalid_last_price(
        bad_price, manager, definition, profile, passport,
        specification_registry, executive_registry):
    """Типы и диапазоны: last_price — конечное положительное число или
    null (bool запрещён)."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = _restamped_state(
        snapshot, lambda state: state.update(last_price=bad_price))
    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(tampered)


def test_restore_rejects_non_finite_last_price(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """NaN/Infinity в состоянии отклоняются fail-closed.

    Примечание: канонический слой H.2 (validators.canonical, принятый
    контракт) отказывается сериализовать NaN/Infinity, поэтому конверт
    с валидным штампом, содержащий NaN, НЕВОЗМОЖЕН В ПРИНЦИПЕ — отказ
    происходит на уровне штампа (CanonicalizationError при пересчёте);
    собственно проверка last_price в validate_snapshot_envelope —
    второй рубеж обороны (например, против повреждённой реализации).
    Оба исхода — контролируемые fail-closed исключения.
    """
    from validators.canonical import CanonicalizationError
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    for bad_price in (float("nan"), float("inf"), float("-inf")):
        # Штамповка такого конверта сама является контролируемым
        # отказом (canonical слой H.2); если бы конверт был собран
        # иначе, отклонил бы собственно restore.
        with pytest.raises((StateIntegrityError, CanonicalizationError)):
            envelope = dict(jsonable(snapshot))
            state = dict(envelope["state"])
            state["last_price"] = bad_price
            envelope["state"] = state
            tampered = stamp_document(envelope)
            target.restore_snapshot(tampered)
        assert target.state_payload()["events_processed"] == 0


def test_restore_rejects_invalid_last_bar(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """last_bar валидируется той же схемой, что и событие BAR_CLOSED."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    broken_bar = dict(BAR_1)
    broken_bar.pop("volume")
    tampered = _restamped_state(
        snapshot, lambda state: state.update(last_bar=broken_bar))
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert "last_bar" in str(excinfo.value)

    tampered_geometry = _restamped_state(
        snapshot,
        lambda state: state.update(
            last_bar={"open": 100.0, "high": 99.0, "low": 98.0,
                      "close": 99.5, "volume": 1}))
    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(tampered_geometry)


def test_restore_rejects_invalid_event_stream_epoch(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """event_stream_epoch: int >= 1, bool запрещён."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    for bad_epoch in (0, -1, True, 1.5, "2", None):
        tampered = _restamped_state(
            snapshot, lambda state: state.update(event_stream_epoch=bad_epoch))
        with pytest.raises(StateIntegrityError):
            target.restore_snapshot(tampered)


def test_restore_rejects_invalid_last_event_fields(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Строгая проверка полей last_event: неизвестные/отсутствующие
    ключи, неизвестный event_type, некорректная метка времени,
    некорректный sequence_number."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)

    def missing_source(state):
        state["last_event"] = {key: value
                               for key, value in state["last_event"].items()
                               if key != "source"}

    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(_restamped_state(snapshot, missing_source))
    assert "source" in str(excinfo.value)

    def unknown_type(state):
        state["last_event"] = dict(state["last_event"],
                                   event_type="SOMETHING_ELSE")

    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(_restamped_state(snapshot, unknown_type))
    assert "event_type" in str(excinfo.value)

    def bad_time(state):
        state["last_event"] = dict(state["last_event"],
                                   event_time="2026-01-02 10:00:00")

    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(_restamped_state(snapshot, bad_time))
    assert "event_time" in str(excinfo.value)

    def bad_sequence(state):
        state["last_event"] = dict(state["last_event"], sequence_number=True)

    with pytest.raises(StateIntegrityError):
        target.restore_snapshot(_restamped_state(snapshot, bad_sequence))


def test_restore_rejects_non_mapping_block_state(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Состояние блока обязано быть отображением (список/строка
    отклоняются явно, а не «где-нибудь потом»)."""
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    tampered = _restamped_state(
        snapshot,
        lambda state: state["blocks"].update(counter=[1, 2, 3]))
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(tampered)
    assert "blocks" in str(excinfo.value)


def test_state_invariants_hold_on_live_instances(active_instance):
    """Прямая проверка инвариантов на «живых» состояниях (не только
    restore): после инициализации и после событий integrity_check
    проходит, согласованность курсора выполняется."""
    from strategy_runtime import RuntimeState
    instance = active_instance
    instance.state_payload()  # состояние существует
    _drive_two_events(instance)
    payload = instance.state_payload()
    assert payload["events_processed"] == 2
    assert len(payload["processed_event_ids"]) == 2
    assert payload["last_event"]["sequence_number"] == 2
    assert payload["last_event"]["event_id"] in payload["processed_event_ids"]
    # Восстановленное из payload состояние проходит integrity_check.
    state = RuntimeState(
        state_version=payload["state_version"],
        event_stream_epoch=payload["event_stream_epoch"],
        events_processed=payload["events_processed"],
        last_event=payload["last_event"],
        session_open=payload["session_open"],
        last_price=payload["last_price"],
        last_bar=payload["last_bar"],
        block_states=payload["blocks"],
        processed_event_ids=frozenset(payload["processed_event_ids"]),
    )
    state.integrity_check(("const_value", "counter", "price_delta"),
                          ("counter", "price_delta"))


# --- persistence -----------------------------------------------------------------

def test_snapshot_store_save_load_roundtrip(tmp_path, manager, definition,
                                            profile, passport,
                                            specification_registry,
                                            executive_registry):
    store = SnapshotStore(str(tmp_path))
    source, target, _ = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    # Snapshot сохраняется, пока источник в ДОПУСТИМОМ для restore
    # статусе (ACTIVE): восстановление FAILED/COMPLETED snapshot
    # запрещено политикой H.3.1. _make_restorable_pair завершает и
    # удаляет источник, поэтому store.save() снимает snapshot в статусе
    # COMPLETED — он ДОЛЖЕН быть отклонён при восстановлении.
    path = store.save(source)
    assert os.path.isfile(path)
    assert store.has(source.runtime_instance_id)
    envelope = store.load(source.runtime_instance_id)
    assert jsonable(envelope)["identity"]["runtime_instance_id"] == \
        source.runtime_instance_id
    assert jsonable(envelope)["lifecycle_status"] == "COMPLETED"
    assert source.state_sha256() is not None
    # Snapshot COMPLETED-источника НЕ восстанавливается (политика).
    with pytest.raises(InvalidLifecycleTransition):
        target.restore_snapshot(envelope)


def test_snapshot_store_roundtrip_of_restorable_snapshot(
        tmp_path, manager, definition, profile, passport,
        specification_registry, executive_registry):
    """Штатный persistence-цикл: сохранение ACTIVE snapshot, безопасная
    загрузка, восстановление в подготовленный экземпляр."""
    store = SnapshotStore(str(tmp_path))
    source = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    source.initialize()
    source.start()
    _drive_two_events(source)
    path = store.save(source)             # статус источника: ACTIVE
    assert os.path.isfile(path)
    assert store.has(source.runtime_instance_id)
    envelope = store.load(source.runtime_instance_id)
    assert jsonable(envelope)["lifecycle_status"] == "ACTIVE"
    source.complete()
    manager.terminate(source.runtime_instance_id)
    target = _prepared_target(manager, definition, profile, passport,
                              specification_registry, executive_registry,
                              source.runtime_instance_id)
    target.restore_snapshot(envelope)
    assert target.state_sha256() == source.state_sha256()


def test_snapshot_store_write_once(tmp_path, active_instance):
    store = SnapshotStore(str(tmp_path))
    store.save(active_instance)
    with pytest.raises(Exception):
        store.save(active_instance)  # перезапись артефактов запрещена


def test_snapshot_store_rejects_damaged_file(tmp_path, active_instance):
    store = SnapshotStore(str(tmp_path))
    store.save(active_instance)
    path = os.path.join(str(tmp_path),
                        f"{active_instance.runtime_instance_id}.snapshot.json")
    with open(path, "r", encoding="utf-8") as handle:
        document = json.load(handle)
    document["state"]["last_price"] = 555.0
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle)
    with pytest.raises(StateIntegrityError):
        store.load(active_instance.runtime_instance_id)


def test_snapshot_store_rejects_missing_directory(tmp_path):
    with pytest.raises(StateIntegrityError):
        SnapshotStore(str(tmp_path / "does_not_exist"))


def test_snapshot_store_rejects_wrong_format(tmp_path, active_instance):
    store = SnapshotStore(str(tmp_path))
    store.save(active_instance)
    path = os.path.join(str(tmp_path),
                        f"{active_instance.runtime_instance_id}.snapshot.json")
    with open(path, "r", encoding="utf-8") as handle:
        document = json.load(handle)
    document["snapshot_schema_version"] = "runtime_snapshot_v1999"
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle)
    with pytest.raises(StateIntegrityError):
        store.load(active_instance.runtime_instance_id)

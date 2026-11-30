# tests/test_d_state.py
# SAMSUNG V4 — STAGE H.3. Управление состоянием (ТЗ H.3 §7, §12, §15).
#
# Проверяются РЕАЛЬНЫЕ эффекты:
#   * snapshot — read-only, глубокая копия, попытки мутации отклоняются;
#   * ранее снятый snapshot не «плавает» вместе с внутренним состоянием;
#   * restore: круговой цикл, продолжение обработки после восстановления;
#   * restore отклоняет: повреждение штампа, чужую identity, чужую
#     версию формата, некорректную структуру, чужой статус;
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
    assert snapshot["snapshot_schema_version"] == "runtime_snapshot_v1"
    assert snapshot["stage"] == "H.3"
    assert snapshot["lifecycle_status"] == "ACTIVE"
    assert snapshot["identity"]["instrument_id"] == "sber"
    state = snapshot["state"]
    assert state["schema_version"] == "runtime_state_v1"
    assert state["state_version"] == 3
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
    snapshot = source.snapshot()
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
    target.initialize()
    return source, target, snapshot


def test_restore_roundtrip_continues_cursor(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    version = target.restore_snapshot(snapshot)
    assert version == 3
    assert target.state_sha256() == source.state_sha256()
    assert target.state_payload()["events_processed"] == 2
    target.start()
    # Курсор восстановлен: следующая последовательность — 3. Дубликат
    # старого event_id отклоняется и после восстановления (политика
    # дубликатов проверяется ДО проверки последовательности).
    with pytest.raises(DuplicateEvent):
        target.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    result = target.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.5}))
    assert result.sequence_number == 3
    assert target.state_payload()["blocks"]["counter"] == {"count": 3}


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


def test_restore_allowed_only_before_activation(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    source, target, snapshot = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    target.start()  # ACTIVE
    with pytest.raises(InvalidLifecycleTransition):
        target.restore_snapshot(snapshot)
    assert target.lifecycle_status is LifecycleStatus.ACTIVE
    target.reset()  # RESET — восстановление снова допустимо
    target.restore_snapshot(snapshot)
    assert target.state_version == snapshot["state"]["state_version"]


def test_restore_does_not_accept_ordinary_dict_of_state(active_instance):
    """Восстановление «голого» состояния (не конверта) отклоняется:
    статус допустим (RESET), но структура не является конвертом."""
    payload = jsonable(active_instance.state_payload())
    active_instance.reset()  # RESET — restore допустим по статусу
    with pytest.raises(StateIntegrityError):
        active_instance.restore_snapshot(payload)
    # Состояние осталось свежим (сброшенным), чужая структура не принята.
    assert active_instance.state_payload()["events_processed"] == 0


# --- persistence -----------------------------------------------------------------

def test_snapshot_store_save_load_roundtrip(tmp_path, manager, definition,
                                            profile, passport,
                                            specification_registry,
                                            executive_registry):
    store = SnapshotStore(str(tmp_path))
    source, target, _ = _make_restorable_pair(
        manager, definition, profile, passport, specification_registry,
        executive_registry)
    path = store.save(source)
    assert os.path.isfile(path)
    assert store.has(source.runtime_instance_id)
    envelope = store.load(source.runtime_instance_id)
    assert jsonable(envelope)["identity"]["runtime_instance_id"] == \
        source.runtime_instance_id
    assert source.state_sha256() is not None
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

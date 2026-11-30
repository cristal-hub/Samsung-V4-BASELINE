# tests/test_f_isolation.py
# SAMSUNG V4 — STAGE H.3. Изоляция состояния (ТЗ H.3 §4, §11, §15).
#
# ЦЕНТРАЛЬНАЯ ЗАДАЧА ЭТАПА. Проверяется ФАКТИЧЕСКОЕ ПОВЕДЕНИЕ при
# последовательной обработке событий, а не «разные Python-объекты»:
#   * одна Definition + один Profile на четырёх парах
#     (SBER/RunA, SBER/RunB, GAZP/RunA, GAZP/RunB) — четыре независимых
#     экземпляра;
#   * чередующиеся события: счётчики/состояния каждого экземпляра
#     отражают ТОЛЬКО его собственные события;
#   * reset одного экземпляра не влияет на остальные;
#   * завершение/удаление одного экземпляра не влияет на остальные;
#   * параллельное существование — manager.find находит ровно нужные.

import json

import pytest

from strategy_runtime import (
    ExecutionRunMismatch,
    InvalidLifecycleTransition,
    LifecycleStatus,
    RuntimeEventType,
)

from tests_helpers import BAR_1, BAR_2, canonical_event


def _create_four_instances(manager, definition, profile, passport,
                           specification_registry, executive_registry):
    instances = {}
    for instrument in ("sber", "gazp"):
        for run in ("run_a", "run_b"):
            instance = manager.create_instance(
                definition=definition, profile=profile, passport=passport,
                specification_registry=specification_registry,
                executive_registry=executive_registry,
                instrument_id=instrument, execution_run_id=run)
            instance.initialize()
            instance.start()
            instances[(instrument, run)] = instance
    return instances


def _counter_of(instance):
    return instance.state_payload()["blocks"]["counter"]["count"]


def _sha_of(instance):
    return instance.state_sha256()


def test_four_instances_are_independent_under_interleaving(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instances = _create_four_instances(manager, definition, profile,
                                       passport, specification_registry,
                                       executive_registry)
    # Чередующиеся события: каждый экземпляр получает СВОЮ
    # последовательность (курсоры независимы).
    plans = {
        ("sber", "run_a"): [
            (1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}),
            (2, RuntimeEventType.BAR_CLOSED, {"bar": BAR_1}),
            (3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}),
            (4, RuntimeEventType.BAR_CLOSED, {"bar": BAR_2}),
            (5, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.5}),
        ],
        ("sber", "run_b"): [
            (1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 200.0}),
            (2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 201.0}),
        ],
        ("gazp", "run_a"): [
            (1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 300.0}),
        ],
        ("gazp", "run_b"): [
            (1, RuntimeEventType.SESSION_STARTED, {}),
            (2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 400.0}),
            (3, RuntimeEventType.BAR_CLOSED, {"bar": BAR_1}),
            (4, RuntimeEventType.SESSION_ENDED, {}),
        ],
    }
    # ЧЕРЕДОВАНИЕ: по одному событию каждого экземпляра за раунд.
    # События привязаны к прогону экземпляра (корректировка H.3.1).
    max_len = max(len(events) for events in plans.values())
    for position in range(max_len):
        for key, events in plans.items():
            if position < len(events):
                sequence, event_type, payload = events[position]
                instances[key].process_event(canonical_event(
                    sequence, event_type, payload,
                    instrument_id=key[0],
                    execution_run_id=key[1],
                    source=f"historical_feed_{key[1]}"))
    # Фактическая изоляция: счётчики отражают только СВОИ события.
    assert _counter_of(instances[("sber", "run_a")]) == 5
    assert _counter_of(instances[("sber", "run_b")]) == 2
    assert _counter_of(instances[("gazp", "run_a")]) == 1
    assert _counter_of(instances[("gazp", "run_b")]) == 4
    # last_price каждого экземпляра — только его собственные данные.
    assert instances[("sber", "run_a")].state_payload()["last_price"] == 100.5
    assert instances[("sber", "run_b")].state_payload()["last_price"] == 201.0
    assert instances[("gazp", "run_a")].state_payload()["last_price"] == 300.0
    assert instances[("gazp", "run_b")].state_payload()["last_price"] == 400.0
    # Сессии независимы: gazp/run_b закрыл сессию, sber/run_a — нет.
    assert instances[("sber", "run_a")].state_payload()["session_open"] is False
    assert instances[("gazp", "run_b")].state_payload()["session_open"] is False
    # Дельты изолированы: у gazp/run_a всего одна цена -> delta=None.
    assert instances[("gazp", "run_a")].state_payload()["blocks"][
        "price_delta"] == {"last_price": 300.0, "updates": 1}


def test_state_of_others_unchanged_by_foreign_events(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instances = _create_four_instances(manager, definition, profile,
                                       passport, specification_registry,
                                       executive_registry)
    baseline = {key: _sha_of(instance)
                for key, instance in instances.items()}
    # Интенсивная обработка на sber/run_a (события привязаны к run_a).
    for sequence in range(1, 6):
        instances[("sber", "run_a")].process_event(canonical_event(
            sequence, RuntimeEventType.MARKET_DATA_UPDATE,
            {"price": 100.0 + sequence},
            instrument_id="sber", execution_run_id="run_a",
            source="historical_feed_run_a"))
    assert _sha_of(instances[("sber", "run_a")]) != baseline[("sber", "run_a")]
    for key in (("sber", "run_b"), ("gazp", "run_a"), ("gazp", "run_b")):
        assert _sha_of(instances[key]) == baseline[key], \
            f"состояние {key} изменилось от ЧУЖИХ событий (утечка)"


def test_reset_of_one_instance_does_not_touch_others(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instances = _create_four_instances(manager, definition, profile,
                                       passport, specification_registry,
                                       executive_registry)
    for sequence in range(1, 4):
        for key, instance in instances.items():
            instance.process_event(canonical_event(
                sequence, RuntimeEventType.MARKET_DATA_UPDATE,
                {"price": 100.0 + sequence},
                instrument_id=key[0], execution_run_id=key[1],
                source=f"feed_{key[1]}"))
    baseline = {key: _sha_of(instance)
                for key, instance in instances.items()}
    manager.reset_instance("rti_0001")  # изолированный reset sber/run_a
    assert instances[("sber", "run_a")].lifecycle_status is \
        LifecycleStatus.RESET
    assert _counter_of(instances[("sber", "run_a")]) == 0
    for key in (("sber", "run_b"), ("gazp", "run_a"), ("gazp", "run_b")):
        assert _sha_of(instances[key]) == baseline[key]
        assert instances[key].lifecycle_status is LifecycleStatus.ACTIVE
    # Сброшенный экземпляр возвращается в работу и продолжает с 1
    # ВНУТРИ НОВОГО потока (epoch 2; события прежнего потока чужого
    # прогона по-прежнему не принимаются).
    instances[("sber", "run_a")].initialize()
    instances[("sber", "run_a")].start()
    instances[("sber", "run_a")].process_event(canonical_event(
        1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 111.0},
        instrument_id="sber", execution_run_id="run_a", stream_epoch=2,
        source="historical_feed_run_a"))
    assert _counter_of(instances[("sber", "run_a")]) == 1
    assert instances[("sber", "run_b")].state_payload()["last_price"] == \
        103.0  # чужой курсор не затронут


def test_completion_and_termination_are_isolated(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instances = _create_four_instances(manager, definition, profile,
                                       passport, specification_registry,
                                       executive_registry)
    for sequence in range(1, 3):
        for key, instance in instances.items():
            instance.process_event(canonical_event(
                sequence, RuntimeEventType.MARKET_DATA_UPDATE,
                {"price": 100.0}, instrument_id=key[0],
                execution_run_id=key[1], source=f"feed_{key[1]}"))
    baseline = {key: _sha_of(instance)
                for key, instance in instances.items()}
    instances[("sber", "run_b")].complete()
    manager.terminate("rti_0002")  # sber/run_b удалён
    assert manager.count() == 3
    assert manager.get("rti_0002") is None
    for key in (("sber", "run_a"), ("gazp", "run_a"), ("gazp", "run_b")):
        assert _sha_of(instances[key]) == baseline[key]
    # Оставшиеся продолжают обработку.
    instances[("gazp", "run_a")].process_event(canonical_event(
        3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 105.0},
        instrument_id="gazp", execution_run_id="run_a",
        source="feed_run_a"))
    assert _counter_of(instances[("gazp", "run_a")]) == 3


def test_manager_find_returns_exact_pairs(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    _create_four_instances(manager, definition, profile, passport,
                           specification_registry, executive_registry)
    sber_run_a = manager.find(execution_run_id="run_a", instrument_id="sber")
    assert [i.runtime_instance_id for i in sber_run_a] == ["rti_0001"]
    run_b = manager.find(execution_run_id="run_b", instrument_id="gazp")
    assert [i.runtime_instance_id for i in run_b] == ["rti_0004"]
    # Один run, два инструмента.
    run_a_all = sorted(
        i.runtime_instance_id for i in manager.find(
            execution_run_id="run_a", instrument_id="sber")) + \
        sorted(i.runtime_instance_id for i in manager.find(
            execution_run_id="run_a", instrument_id="gazp"))
    assert run_a_all == ["rti_0001", "rti_0003"]
    assert manager.find(execution_run_id="run_a", instrument_id="lkoh") == ()


def test_terminate_active_instance_refused(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    from strategy_runtime import InvalidLifecycleTransition
    _create_four_instances(manager, definition, profile, passport,
                           specification_registry, executive_registry)
    with pytest.raises(InvalidLifecycleTransition):
        manager.terminate("rti_0001")  # ACTIVE — удаление запрещено
    assert manager.count() == 4


def test_isolation_survives_snapshot_restore_between_instances(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Snapshot одного экземпляра не восстанавливается в другой
    (разная identity — контроль идентичности запрещает подмену)."""
    instances = _create_four_instances(manager, definition, profile,
                                       passport, specification_registry,
                                       executive_registry)
    source = instances[("sber", "run_a")]
    for sequence in range(1, 4):
        source.process_event(canonical_event(
            sequence, RuntimeEventType.MARKET_DATA_UPDATE,
            {"price": 100.0 + sequence}, instrument_id="sber",
            execution_run_id="run_a", source="historical_feed_run_a"))
    snapshot = source.snapshot()
    target = instances[("gazp", "run_a")]
    from strategy_runtime import StateIntegrityError
    target.reset()  # restore допустим ТОЛЬКО из INITIALIZED (H.3.1)
    target.initialize()  # подготовка целевого экземпляра
    assert _counter_of(target) == 0  # reset законно очистил состояние
    with pytest.raises(StateIntegrityError) as excinfo:
        target.restore_snapshot(snapshot)
    assert "identity" in str(excinfo.value)
    # ЧУЖОЕ состояние не восстановлено: счётчик остался свежим (0),
    # а не sber-овским (3).
    assert _counter_of(target) == 0
    # Остальные экземпляры не затронуты.
    assert _counter_of(instances[("sber", "run_a")]) == 3


# --- привязка событий к execution run между экземплярами (H.3.1) -------

def test_event_of_one_run_not_accepted_by_other_run_instance(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """ТЗ корректировки H.3.1 (п. 3): два экземпляра SBER — Run A и
    Run B. Событие с корректным instrument_id=sber, но
    execution_run_id=run_b передаётся экземпляру Run A — контролируемый
    отказ БЕЗ изменения state, trace и state_version."""
    instances = _create_four_instances(manager, definition, profile,
                                       passport, specification_registry,
                                       executive_registry)
    run_a_instance = instances[("sber", "run_a")]
    run_b_instance = instances[("sber", "run_b")]
    # Оба экземпляра обрабатывают свои события (контроль базовой
    # работоспособности при одинаковых instrument_id).
    run_a_instance.process_event(canonical_event(
        1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0},
        instrument_id="sber", execution_run_id="run_a"))
    run_b_instance.process_event(canonical_event(
        1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 200.0},
        instrument_id="sber", execution_run_id="run_b"))
    baseline_a = (run_a_instance.state_version,
                  run_a_instance.state_sha256(),
                  run_a_instance.lifecycle_status.value)
    trace_a = run_a_instance.execution_trace()
    # Событие прогона B (инструмент корректен!) передаётся экземпляру A.
    foreign_run_event = canonical_event(
        2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 201.0},
        instrument_id="sber", execution_run_id="run_b",
        event_id="evt-run-b-to-a")
    with pytest.raises(ExecutionRunMismatch) as excinfo:
        run_a_instance.process_event(foreign_run_event)
    assert "run_b" in str(excinfo.value)
    assert "run_a" in str(excinfo.value)
    # state, trace и state_version экземпляра A НЕ изменены.
    assert (run_a_instance.state_version, run_a_instance.state_sha256(),
            run_a_instance.lifecycle_status.value) == baseline_a
    assert run_a_instance.execution_trace() == trace_a
    assert run_a_instance.state_payload()["events_processed"] == 1
    assert run_a_instance.state_payload()["last_price"] == 100.0
    # И зеркально: событие прогона A не принимается экземпляром B.
    baseline_b = (run_b_instance.state_version,
                  run_b_instance.state_sha256(),
                  run_b_instance.lifecycle_status.value)
    with pytest.raises(ExecutionRunMismatch):
        run_b_instance.process_event(canonical_event(
            2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0},
            instrument_id="sber", execution_run_id="run_a",
            event_id="evt-run-a-to-b"))
    assert (run_b_instance.state_version, run_b_instance.state_sha256(),
            run_b_instance.lifecycle_status.value) == baseline_b
    assert run_b_instance.state_payload()["last_price"] == 200.0

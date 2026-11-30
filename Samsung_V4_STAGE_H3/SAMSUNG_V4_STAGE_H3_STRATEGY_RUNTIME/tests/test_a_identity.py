# tests/test_a_identity.py
# SAMSUNG V4 — STAGE H.3. Identity Runtime Instance (ТЗ H.3 §3.4, §11, §15).
#
# Проверяются РЕАЛЬНЫЕ эффекты (не наличие классов):
#   * создание экземпляра даёт ПОЛНУЮ identity и начальные значения
#     lifecycle_status/state_version;
#   * уникальность identity и невозможность случайного конфликта;
#   * детерминированная генерация идентификаторов для тестов;
#   * одно и то же сочетание Definition+Profile на четырёх парах
#     (instrument, run) — четыре независимых экземпляра.

import json

import pytest

from strategy_runtime import (
    InvalidRuntimeIdentity,
    LifecycleStatus,
    RuntimeManager,
    SequentialIdGenerator,
)


def test_instance_creation_assigns_full_identity(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    instance = manager.create_instance(
        definition=definition,
        profile=profile,
        passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber",
        execution_run_id="run_a",
    )
    identity = instance.identity
    assert identity.runtime_instance_id == "rti_0001"
    assert identity.strategy_id == "runtime_pipeline_demo"
    assert identity.strategy_version == "1.0.0"
    assert identity.definition_hash == definition.definition_sha256()
    assert identity.profile_id == "runtime_demo_profile"
    assert identity.profile_version == "1.0.0"
    assert identity.instrument_id == "sber"
    assert identity.execution_run_id == "run_a"
    # lifecycle_status/state_version — изменяемые атрибуты экземпляра.
    assert instance.lifecycle_status is LifecycleStatus.CREATED
    assert instance.state_version == 0
    assert instance.definition_hash == passport.definition_sha256


def test_identity_frozen_and_jsonable(active_instance):
    identity = active_instance.identity
    with pytest.raises(Exception):
        identity.runtime_instance_id = "rti_hacked"
    payload = identity.as_dict()
    assert set(payload) == {
        "runtime_instance_id", "strategy_id", "strategy_version",
        "definition_hash", "profile_id", "profile_version",
        "instrument_id", "execution_run_id"}
    assert json.dumps(payload, sort_keys=True)  # JSON-совместимость


def test_deterministic_generator_sequence():
    generator = SequentialIdGenerator()
    assert generator() == "rti_0001"
    assert generator() == "rti_0002"
    fresh = SequentialIdGenerator()
    assert fresh() == "rti_0001"  # воспроизводимая идентификация (ТЗ §9)


def test_uuid_generator_unique_and_valid():
    from strategy_runtime import make_uuid_runtime_instance_id
    seen = set()
    for _ in range(200):
        value = make_uuid_runtime_instance_id()
        assert isinstance(value, str) and value.startswith("rti_")
        seen.add(value)
    assert len(seen) == 200  # уникальность без конфликтов


def test_explicit_runtime_instance_id_conflict_rejected(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a",
        runtime_instance_id="my_explicit_instance")
    with pytest.raises(InvalidRuntimeIdentity):
        manager.create_instance(
            definition=definition, profile=profile, passport=passport,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="gazp", execution_run_id="run_b",
            runtime_instance_id="my_explicit_instance")


def test_identity_key_conflict_rejected(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """Повторное создание ТОГО ЖЕ сочетания (run, instrument, definition,
    profile) запрещено — второй экземпляр был бы неотличим."""
    manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    with pytest.raises(InvalidRuntimeIdentity):
        manager.create_instance(
            definition=definition, profile=profile, passport=passport,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")


def test_same_definition_profile_four_pairs_allowed(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    """ТЗ H.3 §4: SBER/RunA, SBER/RunB, GAZP/RunA, GAZP/RunB — четыре
    независимых экземпляра при идентичных Definition и Profile."""
    created = []
    for instrument in ("sber", "gazp"):
        for run in ("run_a", "run_b"):
            created.append(manager.create_instance(
                definition=definition, profile=profile, passport=passport,
                specification_registry=specification_registry,
                executive_registry=executive_registry,
                instrument_id=instrument, execution_run_id=run))
    assert manager.count() == 4
    assert len({i.runtime_instance_id for i in created}) == 4
    found = manager.find(execution_run_id="run_a", instrument_id="gazp")
    assert len(found) == 1 and found[0].instrument_id == "gazp"
    assert found[0].execution_run_id == "run_a"


def test_invalid_identifiers_rejected(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    for bad_instrument in ("SBER", "sber!", "", 123, "a"):
        with pytest.raises(InvalidRuntimeIdentity):
            manager.create_instance(
                definition=definition, profile=profile, passport=passport,
                specification_registry=specification_registry,
                executive_registry=executive_registry,
                instrument_id=bad_instrument, execution_run_id="run_a")
    for bad_run in ("RUN_A", "run a", "", 5):
        with pytest.raises(InvalidRuntimeIdentity):
            manager.create_instance(
                definition=definition, profile=profile, passport=passport,
                specification_registry=specification_registry,
                executive_registry=executive_registry,
                instrument_id="sber", execution_run_id=bad_run)


def test_manager_require_unknown_id(manager):
    assert manager.get("rti_missing") is None
    with pytest.raises(InvalidRuntimeIdentity):
        manager.require("rti_missing")

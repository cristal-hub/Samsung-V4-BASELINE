# tests/test_f_isolation.py
# SAMSUNG V4 — STAGE H.2. Группа F: Isolation tests (ТЗ §12.F).
#   разные профили не разделяют изменяемое состояние; разные
#   инструменты не разделяют состояние; повторная загрузка не меняет
#   исходный Definition; изменение одного профиля не изменяет остальные.

import copy

import pytest

from parameter_profiles import ParameterProfile
from parameter_profiles.validate import validate_profile
from strategy_definitions import DefinitionDocument
from validators.errors import H2Error
from conftest import CANONICAL_DEFINITION, CANONICAL_PARAMS, \
    make_profile_mapping


def test_profiles_independent_from_source_mapping():
    """Изменение исходного mapping ПОСЛЕ загрузки не влияет на профиль."""
    mapping = make_profile_mapping()
    profile = ParameterProfile.from_mapping(mapping)
    mapping["params"]["trend_filter.adx_period"] = 999
    mapping["params"]["vol_filter.spike_factor"] = 99.0
    assert profile.params["trend_filter.adx_period"] == 14
    assert profile.params["vol_filter.spike_factor"] == 1.5


def test_profiles_do_not_share_state(definition, registry):
    """Два профиля — независимые значения; изменение mapping второго
    не меняет первый."""
    mapping_a = make_profile_mapping(profile_id="alpha_demo")
    mapping_b = make_profile_mapping(
        profile_id="beta_demo",
        params={**CANONICAL_PARAMS, "vol_filter.spike_factor": 2.0})
    profile_a = ParameterProfile.from_mapping(mapping_a)
    profile_b = ParameterProfile.from_mapping(mapping_b)
    assert profile_a.params["vol_filter.spike_factor"] == 1.5
    assert profile_b.params["vol_filter.spike_factor"] == 2.0
    # as_dict возвращает глубокую копию — внешняя мутация не влияет
    snapshot = profile_a.as_dict()
    snapshot["params"]["trend_filter.adx_period"] = 777
    assert profile_a.params["trend_filter.adx_period"] == 14


def test_profile_payload_mutation_attempt_frozen(profile):
    with pytest.raises(Exception):
        profile.params["trend_filter.adx_period"] = 999


def test_definition_frozen(definition):
    with pytest.raises(Exception):
        definition.strategy_id = "hacked"


def test_reload_does_not_mutate_source(definition, registry):
    """Повторная загрузка не меняет исходный Definition (ТЗ §12.F)."""
    payload = definition.as_dict()
    restored = DefinitionDocument.from_mapping(payload)
    restored_payload = restored.as_dict()
    restored_payload["blocks"][0]["instance_id"] = "hacked_instance"
    assert definition.blocks[0].instance_id == "trend_filter"
    assert payload == definition.as_dict()


def test_definition_store_register_copies_no_shared_mutable(
        registry):
    document_a = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    document_b = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    assert document_a.definition_sha256() == \
        document_b.definition_sha256()
    # независимые объекты: один не «мутирует» другой
    assert document_a is not document_b
    assert document_a.blocks is not document_b.blocks


def test_different_instruments_no_shared_selection_state(
        definition_store, profile_store, registry):
    from active_selection import ActiveSelectionManager
    manager = ActiveSelectionManager(definition_store, profile_store,
                                     registry)
    manager.activate(strategy_id="user_trend_example",
                     strategy_version="1.0.0",
                     profile_id="conservative_demo",
                     profile_version="1.0.0",
                     scope={"scope_type": "INSTRUMENT",
                            "figi": "BBG000000001", "ticker": "SBER"},
                     activated_at_utc="2026-11-30T10:00:00Z")
    manager.activate(strategy_id="user_trend_example",
                     strategy_version="1.0.0",
                     profile_id="conservative_demo",
                     profile_version="1.0.0",
                     scope={"scope_type": "INSTRUMENT",
                            "figi": "BBG000000002", "ticker": "GAZP"},
                     activated_at_utc="2026-11-30T10:01:00Z")
    sber = manager.current_for_instrument("BBG000000001", "SBER")
    gazp = manager.current_for_instrument("BBG000000002", "GAZP")
    assert sber.selection_id != gazp.selection_id
    # изменение копии scope не влияет на записи
    sber_payload = sber.as_dict()
    sber_payload["scope"]["figi"] = "HACKED"
    assert sber.scope["figi"] == "BBG000000001"
    assert gazp.scope["figi"] == "BBG000000002"


def test_registry_entries_frozen(registry):
    entry = registry.require("ema", "1.0.0")
    with pytest.raises(Exception):
        entry.block_id = "hijacked"


def test_promote_does_not_affect_other_blocks(registry):
    fixture = {
        "block_id": "test_iso_a", "block_version": "1.0.0",
        "family": "volume", "purpose": "fixture A",
        "inputs": [], "outputs": ["x"], "param_specs": [],
        "required_history_hint": 0, "stateful": False,
        "state_requirements": [],
        "historical_engine_compatibility": {"supported": False,
                                            "engines": [], "notes": ""},
        "usage_constraints": [], "contract_version": "block_contract_v1",
        "status": "REGISTERED", "fixture": False,
    }
    fixture_b = dict(fixture, block_id="test_iso_b")
    registry.register(fixture)
    registry.register(fixture_b)
    registry.promote(dict(fixture, status="IMPLEMENTED",
                          implementation_ref="tests.iso_a"))
    assert registry.require("test_iso_a", "1.0.0").status.value == \
        "IMPLEMENTED"
    assert registry.require("test_iso_b", "1.0.0").status.value == \
        "REGISTERED"


def test_canonical_json_no_shared_container_mutation():
    from validators.canonical import canonical_json
    payload = {"b": [1, 2], "a": {"c": 3}}
    text1 = canonical_json(payload)
    payload["a"]["c"] = 4
    text2 = canonical_json({"b": [1, 2], "a": {"c": 3}})
    assert text1 == text2


def test_profile_validation_reads_not_writes_sources(definition, registry):
    params = dict(CANONICAL_PARAMS)
    source = make_profile_mapping(params=params)
    frozen_snapshot = copy.deepcopy(source)
    profile = ParameterProfile.from_mapping(source)
    validate_profile(profile, definition, registry)
    assert source == frozen_snapshot


def test_document_dict_deep_copy(definition):
    doc_dict = definition.as_dict()
    doc_dict["constraints"]["long_only"] = False
    assert definition.constraints["long_only"] is True


def test_bridge_cache_isolation():
    """Мост возвращает согласованный модуль; сброс кэша не ломает работу."""
    from compat import stage_a_bridge
    module_first = stage_a_bridge.get_strategy_api()
    module_second = stage_a_bridge.get_strategy_api()
    assert module_first is module_second
    stage_a_bridge.reset_bridge_cache()
    module_after_reset = stage_a_bridge.get_strategy_api()
    assert module_after_reset is module_first or \
        hasattr(module_after_reset, "ParamSpec")

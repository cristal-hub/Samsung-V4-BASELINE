# tests/test_d_passports.py
# SAMSUNG V4 — STAGE H.2. Группа D: Passport tests (ТЗ §12.D).
#   одинаковый Definition -> одинаковый hash; изменение Definition ->
#   другой hash; изменение версии блока -> другой hash; изменение
#   существенных параметров -> другой config hash; несовпадение
#   Passport и Definition -> fail-closed.

import copy

import pytest

from parameter_profiles import ParameterProfile
from parameter_profiles.validate import validate_profile
from strategy_passports import (
    build_passport,
    verify_passport,
    verify_passport_sha256_integrity,
)
from strategy_passports.builder import StrategyPassport
from validators.errors import PassportError, PassportMismatchError
from conftest import CANONICAL_DEFINITION, CANONICAL_PARAMS


def test_same_definition_same_passport(registry, definition):
    p1 = build_passport(definition, registry)
    p2 = build_passport(definition, registry)
    assert p1.as_dict() == p2.as_dict()
    assert p1.passport_sha256 == p2.passport_sha256


def test_definition_change_changes_passport(registry, definition):
    p1 = build_passport(definition, registry)
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    del mapping["entry_logic"]["veto"]  # изменение логики
    changed = __import__("strategy_definitions").DefinitionDocument \
        .from_mapping(mapping)
    p2 = build_passport(changed, registry)
    assert p2.definition_sha256 != p1.definition_sha256
    assert p2.passport_sha256 != p1.passport_sha256


def test_block_version_change_changes_passport(registry, definition):
    p1 = build_passport(definition, registry)
    # регистрируем НОВУЮ ВЕРСИЮ существующего блока (изменение версии
    # материально: ТЗ §7)
    old_entry = registry.require("adx_regime", "1.0.0").as_dict()
    registry.register(dict(old_entry, block_version="1.0.1"))
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["blocks"][0]["block_version"] = "1.0.1"
    changed = __import__("strategy_definitions").DefinitionDocument \
        .from_mapping(mapping)
    p2 = build_passport(changed, registry)
    assert p2.passport_sha256 != p1.passport_sha256
    blocks_by_id = {b["instance_id"]: b for b in p2.payload["blocks"]}
    assert blocks_by_id["trend_filter"]["block_version"] == "1.0.1"


def test_registry_change_changes_catalog_hash(registry, definition):
    p1 = build_passport(definition, registry)
    fixture = {
        "block_id": "test_extra_block", "block_version": "1.0.0",
        "family": "volume", "purpose": "fixture для проверки отпечатка",
        "inputs": [], "outputs": ["x"], "param_specs": [],
        "required_history_hint": 0, "stateful": False,
        "state_requirements": [],
        "historical_engine_compatibility": {"supported": False,
                                            "engines": [], "notes": ""},
        "usage_constraints": [], "contract_version": "block_contract_v1",
        "status": "REGISTERED", "fixture": False,
    }
    registry.register(fixture)
    p2 = build_passport(definition, registry)
    assert p2.payload["block_catalog_sha256"] != \
        p1.payload["block_catalog_sha256"]
    assert p2.passport_sha256 != p1.passport_sha256


def test_param_change_changes_config_hash(definition, registry):
    """Изменение существенного параметра -> другой config_hash."""
    params_a = dict(CANONICAL_PARAMS)
    params_b = dict(CANONICAL_PARAMS)
    params_b["exit_stop.stop_fraction"] = 0.03
    a = validate_profile(
        ParameterProfile.from_mapping(
            __import__("conftest").make_profile_mapping(params=params_a)),
        definition, registry)
    b = validate_profile(
        ParameterProfile.from_mapping(
            __import__("conftest").make_profile_mapping(params=params_b)),
        definition, registry)
    assert a.config_hash != b.config_hash


def test_passport_structure(definition, registry):
    passport = build_passport(definition, registry)
    payload = passport.payload
    assert payload["schema_version"] == "strategy_passport_v1"
    assert payload["strategy_id"] == "user_trend_example"
    assert payload["activation_mode"] == "REGRESSION_ONLY"
    assert "trend_filter.adx_period" in payload["required_params"]
    assert payload["engine_support_status"] == "NOT_PROVEN"
    assert payload["supported_engines"] == []
    assert payload["entry_exit_summary"] == {
        "mandatory_items": 2, "veto_items": 1,
        "scoring_groups": 0, "exit_rules": 1}
    param_names = [spec["name"] for spec in payload["param_specs"]]
    assert param_names == sorted(param_names)
    assert set(payload["required_params"] + payload["optional_params"]) == \
        set(param_names)


def test_passport_records_block_status_honestly(registry, definition):
    """Паспорт отражает РЕАЛЬНЫЙ статус блоков (в H.2 — SPECIFIED)."""
    passport = build_passport(definition, registry)
    statuses = {b["status"] for b in passport.payload["blocks"]}
    assert statuses == {"SPECIFIED"}


def test_verify_passport_accepts_correct(definition, registry):
    passport = build_passport(definition, registry)
    assert verify_passport(passport, definition, registry) == \
        passport.passport_sha256


def test_verify_passport_rejects_definition_tampering(registry, definition):
    passport = build_passport(definition, registry)
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["description"] = "изменённое описание задним числом"
    tampered = __import__("strategy_definitions").DefinitionDocument \
        .from_mapping(mapping)
    with pytest.raises(PassportMismatchError, match="fail-closed"):
        verify_passport(passport, tampered, registry)


def test_verify_passport_rejects_registry_tampering(definition):
    registry_a = __import__("block_registry").BlockRegistry()
    __import__("block_registry").register_initial_catalog(registry_a)
    registry_b = __import__("block_registry").BlockRegistry()
    __import__("block_registry").register_initial_catalog(registry_b)
    fixture = {
        "block_id": "zz_extra", "block_version": "1.0.0",
        "family": "volume", "purpose": "fixture",
        "inputs": [], "outputs": ["x"], "param_specs": [],
        "required_history_hint": 0, "stateful": False,
        "state_requirements": [],
        "historical_engine_compatibility": {"supported": False,
                                            "engines": [], "notes": ""},
        "usage_constraints": [], "contract_version": "block_contract_v1",
        "status": "REGISTERED", "fixture": False,
    }
    registry_b.register(fixture)
    passport = build_passport(definition, registry_a)
    with pytest.raises(PassportMismatchError, match="fail-closed"):
        verify_passport(passport, definition, registry_b)


def test_passport_self_hash_integrity(definition, registry):
    passport = build_passport(definition, registry)
    assert verify_passport_sha256_integrity(passport) == \
        passport.passport_sha256
    tampered_payload = dict(passport.payload)
    tampered_payload["family"] = "mean_reversion"
    broken = StrategyPassport(tampered_payload)
    with pytest.raises(PassportMismatchError, match="passport_sha256"):
        verify_passport_sha256_integrity(broken)


def test_from_mapping_rejects_missing_fields(definition, registry):
    passport = build_passport(definition, registry)
    broken = dict(passport.payload)
    del broken["required_params"]
    with pytest.raises(PassportError, match="обязательное поле"):
        StrategyPassport.from_mapping(broken)
    with pytest.raises(PassportError, match="неизвестные ключи"):
        StrategyPassport.from_mapping({**passport.payload, "extra": 1})


def test_compatible_profiles_binding(definition, registry):
    passport = build_passport(definition, registry)
    binding = passport.payload["compatible_profiles"]
    assert binding["schema_version"] == "parameter_profile_v1"
    assert binding["strategy_id"] == definition.strategy_id
    assert binding["strategy_version"] == definition.strategy_version

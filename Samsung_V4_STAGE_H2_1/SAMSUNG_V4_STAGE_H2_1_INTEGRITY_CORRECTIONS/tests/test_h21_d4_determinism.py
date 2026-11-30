# tests/test_h21_d4_determinism.py
# SAMSUNG V4 — STAGE H.2.1. Группа D4: детерминизм сериализации и хешей
# ПОСЛЕ исправлений (ТЗ H.2.1 §7 D4).
#
# Для одинаковых входных данных результаты совпадают:
#   * canonical JSON; definition_sha256; passport_sha256; profile_hash;
#     config_hash; catalog_sha256 — каждый равен золотому якорю,
#     вычисленному на НЕИЗМЕНЁННОМ H.2 (173a8f81);
#   * повторная загрузка и повторная сериализация дают те же байты.

import copy
import json

from block_registry import BlockRegistry, register_initial_catalog
from parameter_profiles import ParameterProfile
from parameter_profiles.validate import profile_hash_of, validate_profile
from strategy_definitions import DefinitionDocument
from strategy_passports.builder import build_passport
from strategy_passports.verify import verify_passport, \
    verify_passport_sha256_integrity
from validators.canonical import canonical_json, canonical_sha256

from conftest import (
    CANONICAL_DEFINITION,
    CANONICAL_PARAMS,
    make_profile_mapping,
)
from h21_golden import (
    CATALOG_SHA256_GOLDEN,
    CONFIG_HASH_GOLDEN,
    DEFINITION_SHA256_GOLDEN,
    PASSPORT_SHA256_GOLDEN,
    PROFILE_HASH_GOLDEN,
)


def _registry() -> BlockRegistry:
    registry = BlockRegistry()
    register_initial_catalog(registry)
    return registry


def _profile(definition, registry) -> ParameterProfile:
    profile = ParameterProfile.from_mapping(make_profile_mapping())
    validate_profile(profile, definition, registry)
    return profile


# --- D4.1 canonical JSON --------------------------------------------------------

def test_d4_1_canonical_json_deterministic_and_order_independent():
    shuffled = {
        "constraints": {"long_only": True, "requires_calendar": False},
        "strategy_id": "user_trend_example",
        "blocks": [
            {"role": "entry_filter", "block_version": "1.0.0",
             "block_id": "adx_regime", "instance_id": "trend_filter"},
        ],
        "strategy_version": "1.0.0",
        "schema_version": "strategy_definition_v1",
    }
    ordered = {
        "schema_version": "strategy_definition_v1",
        "strategy_id": "user_trend_example",
        "strategy_version": "1.0.0",
        "blocks": [
            {"instance_id": "trend_filter", "block_id": "adx_regime",
             "block_version": "1.0.0", "role": "entry_filter"},
        ],
        "constraints": {"long_only": True, "requires_calendar": False},
    }
    assert canonical_json(shuffled) == canonical_json(ordered)
    assert canonical_sha256(shuffled) == canonical_sha256(ordered)
    # повторные вызовы дают те же байты
    assert canonical_json(ordered) == canonical_json(ordered)


# --- D4.2 definition_sha256 ------------------------------------------------------

def test_d4_2_definition_sha256_matches_h2_anchor():
    definition = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    assert definition.definition_sha256() == DEFINITION_SHA256_GOLDEN
    # повторная загрузка + повторная сериализация
    restored = DefinitionDocument.from_mapping(definition.as_dict())
    assert restored.definition_sha256() == DEFINITION_SHA256_GOLDEN
    assert canonical_json(restored.as_dict()) == \
        canonical_json(definition.as_dict())
    # mutation source mapping после загрузки не влияет
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    document = DefinitionDocument.from_mapping(mapping)
    mapping["entry_logic"]["mandatory"][0]["condition_id"] = "hacked"
    assert document.definition_sha256() == DEFINITION_SHA256_GOLDEN


# --- D4.3 passport_sha256 ---------------------------------------------------------

def test_d4_3_passport_sha256_matches_h2_anchor():
    definition = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    registry = _registry()
    passport = build_passport(definition, registry)
    assert passport.passport_sha256 == PASSPORT_SHA256_GOLDEN
    # повторная сборка (новые объекты)
    again = build_passport(
        DefinitionDocument.from_mapping(CANONICAL_DEFINITION), _registry())
    assert again.passport_sha256 == PASSPORT_SHA256_GOLDEN
    # self-hash и полная сверка
    assert verify_passport_sha256_integrity(passport) == \
        PASSPORT_SHA256_GOLDEN
    assert verify_passport(passport, definition, registry) == \
        PASSPORT_SHA256_GOLDEN


# --- D4.4 profile_hash -----------------------------------------------------------

def test_d4_4_profile_hash_matches_h2_anchor(definition, registry):
    profile = _profile(definition, registry)
    assert profile_hash_of(profile) == PROFILE_HASH_GOLDEN
    restored = ParameterProfile.from_mapping(profile.as_dict())
    assert profile_hash_of(restored) == PROFILE_HASH_GOLDEN
    assert canonical_json(restored.identity_payload()) == \
        canonical_json(profile.identity_payload())


# --- D4.5 config_hash ------------------------------------------------------------

def test_d4_5_config_hash_matches_h2_anchor(definition, registry):
    profile = _profile(definition, registry)
    validated = validate_profile(profile, definition, registry)
    assert validated.config_hash == CONFIG_HASH_GOLDEN
    # повторная валидация нового экземпляра профиля
    again = validate_profile(
        ParameterProfile.from_mapping(make_profile_mapping()),
        DefinitionDocument.from_mapping(CANONICAL_DEFINITION), _registry())
    assert again.config_hash == CONFIG_HASH_GOLDEN


# --- D4.6 catalog_sha256 -----------------------------------------------------------

def test_d4_6_catalog_sha256_matches_h2_anchor():
    registry = _registry()
    assert registry.catalog_sha256() == CATALOG_SHA256_GOLDEN
    # повторный реестр из того же каталога
    assert _registry().catalog_sha256() == CATALOG_SHA256_GOLDEN


# --- D4.7 полный контур reload/serialize ---------------------------------------------

def test_d4_7_full_reload_cycle_stable(definition, registry):
    from strategy_passports.builder import StrategyPassport
    payload = definition.as_dict()
    text_1 = canonical_json(payload)
    document = DefinitionDocument.from_mapping(json.loads(text_1))
    text_2 = canonical_json(document.as_dict())
    assert text_1 == text_2
    passport = build_passport(document, registry)
    passport_text_1 = canonical_json(passport.as_dict())
    passport_restored = StrategyPassport.from_mapping(
        json.loads(passport_text_1))
    assert canonical_json(passport_restored.as_dict()) == passport_text_1
    assert passport_restored.passport_sha256 == PASSPORT_SHA256_GOLDEN


# --- D4.8 deep_freeze/jsonable_copy прозрачны для хеша --------------------------------

def test_d4_8_freeze_thaw_hash_transparent():
    payload = copy.deepcopy(CANONICAL_DEFINITION)
    before = canonical_sha256(payload)
    from validators.immutability import deep_freeze, jsonable_copy
    frozen = deep_freeze(payload)
    after = canonical_sha256(jsonable_copy(frozen))
    assert before == after
    # исходник изменён после заморозки — hash замороженного не меняется
    payload["blocks"][0]["instance_id"] = "hacked"
    assert canonical_sha256(jsonable_copy(frozen)) == after

# tests/test_b_profiles.py
# SAMSUNG V4 — STAGE H.2. Группа B: Parameter Profile tests (ТЗ §12.B).
#   несколько профилей одной стратегии; соответствие Definition;
#   неверные типы; значения вне диапазона; отсутствующие параметры;
#   лишние параметры; несовпадение версий; независимость профилей.

import copy

import pytest

from parameter_profiles import ParameterProfile
from parameter_profiles.validate import (
    profile_hash_of,
    validate_profile,
)
from parameter_profiles.store import ProfileStore
from validators.errors import ProfileError
from conftest import CANONICAL_PARAMS, make_profile_mapping


def test_valid_profile_passes(profile, definition, registry):
    validated = validate_profile(profile, definition, registry)
    assert len(validated.config_hash) == 64
    assert validated.normalized_params["trend_filter.adx_period"] == 14


def test_multiple_profiles_one_definition(definition, registry):
    """Один Definition -> несколько независимых профилей (ТЗ §5)."""
    variations = {
        "conservative_demo": {"trend_filter.trend_threshold": 25.0},
        "balanced_demo": {"trend_filter.trend_threshold": 20.0},
        "aggressive_demo": {"trend_filter.trend_threshold": 15.0},
    }
    config_hashes = {}
    for profile_id, overrides in variations.items():
        params = dict(CANONICAL_PARAMS)
        params.update(overrides)
        profile = ParameterProfile.from_mapping(
            make_profile_mapping(profile_id=profile_id, params=params))
        validated = validate_profile(profile, definition, registry)
        config_hashes[profile_id] = validated.config_hash
    # разные значения -> РАЗНЫЕ config_hash (идентичность различима)
    assert len(set(config_hashes.values())) == 3


def test_profiles_do_not_mutate_definition(profile, definition, registry):
    payload_before = definition.as_dict()
    validate_profile(profile, definition, registry)
    assert definition.as_dict() == payload_before


def test_wrong_type_rejected_stage_a(definition, registry):
    params = dict(CANONICAL_PARAMS)
    params["trend_filter.adx_period"] = "fourteen"  # строка вместо int
    profile = ParameterProfile.from_mapping(
        make_profile_mapping(params=params))
    with pytest.raises(ProfileError, match="валидацию Stage A"):
        validate_profile(profile, definition, registry)


def test_bool_as_int_rejected(definition, registry):
    params = dict(CANONICAL_PARAMS)
    params["trend_filter.hysteresis_candles"] = True  # bool не int
    profile = ParameterProfile.from_mapping(
        make_profile_mapping(params=params))
    with pytest.raises(ProfileError, match="валидацию Stage A"):
        validate_profile(profile, definition, registry)


def test_out_of_range_rejected(definition, registry):
    params = dict(CANONICAL_PARAMS)
    params["trend_filter.trend_threshold"] = 150.0  # максимум 100
    profile = ParameterProfile.from_mapping(
        make_profile_mapping(params=params))
    with pytest.raises(ProfileError, match="больше максимума"):
        validate_profile(profile, definition, registry)


def test_missing_required_param_rejected(definition, registry):
    params = dict(CANONICAL_PARAMS)
    del params["entry_histogram_min"]  # required=true (definition-level)
    profile = ParameterProfile.from_mapping(
        make_profile_mapping(params=params))
    with pytest.raises(ProfileError, match="обязательный параметр|привязки"):
        validate_profile(profile, definition, registry)


def test_extra_unknown_param_rejected(definition, registry):
    params = dict(CANONICAL_PARAMS)
    params["hacky_free_param"] = 1
    profile = ParameterProfile.from_mapping(
        make_profile_mapping(params=params))
    with pytest.raises(ProfileError):
        validate_profile(profile, definition, registry)


def test_nan_rejected(definition, registry):
    params = dict(CANONICAL_PARAMS)
    params["entry_histogram_min"] = float("nan")
    with pytest.raises(Exception):
        ParameterProfile.from_mapping(make_profile_mapping(params=params))


def test_strategy_version_mismatch_rejected(definition, registry):
    """Профиль другой версии definition не применяется автоматически."""
    profile = ParameterProfile.from_mapping(
        make_profile_mapping(strategy_version="9.9.9"))
    with pytest.raises(ProfileError, match="другой версии"):
        validate_profile(profile, definition, registry)


def test_strategy_id_mismatch_rejected(definition, registry):
    profile = ParameterProfile.from_mapping(
        make_profile_mapping(strategy_id="other_strategy"))
    with pytest.raises(ProfileError, match="strategy_id"):
        validate_profile(profile, definition, registry)


def test_binding_without_value_rejected(definition, registry):
    mapping = make_profile_mapping()
    # значение удалено, привязка осталась -> «привязки без значений»
    del mapping["params"]["momentum.fast_period"]
    profile = ParameterProfile.from_mapping(mapping)
    with pytest.raises(ProfileError, match="без значений"):
        validate_profile(profile, definition, registry)


def test_binding_to_undeclared_param_rejected(definition, registry):
    mapping = make_profile_mapping()
    mapping["params"]["momentum.magic_number"] = 5
    mapping["param_spec_bindings"].append({
        "param_name": "momentum.magic_number",
        "source": {"kind": "block_instance", "instance_id": "momentum"},
    })
    profile = ParameterProfile.from_mapping(mapping)
    with pytest.raises(ProfileError, match="необъявленный"):
        validate_profile(profile, definition, registry)


def test_wrong_binding_kind_rejected(definition, registry):
    mapping = make_profile_mapping()
    for binding in mapping["param_spec_bindings"]:
        if binding["param_name"] == "entry_histogram_min":
            binding["source"] = {"kind": "block_instance",
                                 "instance_id": "momentum"}
    with pytest.raises(ProfileError, match="block_instance"):
        profile = ParameterProfile.from_mapping(mapping)
        validate_profile(profile, definition, registry)


def test_created_at_not_in_profile_hash():
    """created_at_utc/notes — метаданные: не входят в profile_hash."""
    a = ParameterProfile.from_mapping(make_profile_mapping(
        created_at_utc="2026-01-01T00:00:00Z"))
    b = ParameterProfile.from_mapping(make_profile_mapping(
        created_at_utc="2030-12-31T23:59:59Z"))
    assert profile_hash_of(a) == profile_hash_of(b)


def test_param_change_changes_profile_hash_and_config_hash(
        definition, registry):
    a = validate_profile(
        ParameterProfile.from_mapping(make_profile_mapping()),
        definition, registry)
    params = dict(CANONICAL_PARAMS)
    params["vol_filter.spike_factor"] = 2.0
    b = validate_profile(
        ParameterProfile.from_mapping(make_profile_mapping(params=params)),
        definition, registry)
    assert a.profile_hash != b.profile_hash
    assert a.config_hash != b.config_hash


def test_profile_store_duplicate_rejected():
    store = ProfileStore()
    profile = ParameterProfile.from_mapping(make_profile_mapping())
    store.register(profile)
    with pytest.raises(ProfileError, match="уже сохранён"):
        store.register(ParameterProfile.from_mapping(
            make_profile_mapping()))


def test_profile_store_unknown_profile_rejected():
    store = ProfileStore()
    with pytest.raises(ProfileError, match="неизвестный профиль"):
        store.require("user_trend_example", "ghost_profile", "1.0.0")


def test_profile_store_versions_of(profile):
    store = ProfileStore()
    store.register(profile)
    second = ParameterProfile.from_mapping(
        make_profile_mapping(profile_version="1.1.0"))
    store.register(second)
    assert store.versions_of("user_trend_example",
                             "conservative_demo") == ("1.0.0", "1.1.0")

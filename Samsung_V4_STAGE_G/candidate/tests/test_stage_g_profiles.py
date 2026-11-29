# tests/test_stage_g_profiles.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.
# Тесты механизма профилей: загрузка, валидация, fingerprint, реестр,
# fail-closed семантика, отсутствие fallback и частичного применения.
# Все тесты детерминированные, полностью офлайн (ТЗ Stage G §9).

from __future__ import annotations

import dataclasses

import pytest

import strategy_profiles as sp
from strategy_profiles.models import (
    ALL_PARAMETER_KEYS,
    ProfileCompatibilityError,
    ProfileDefinition,
    ProfileError,
    ProfileStructureError,
    ProfileValidationError,
    RegistryIntegrityError,
    ResolvedProfile,
    UnknownProfileError,
)

FIXED_TS = "2026-11-29T12:00:00+00:00"


def _baseline_params(**overrides):
    params = dict(sp.BASELINE_PROFILE.parameters)
    params.update(overrides)
    return params


# ===========================================================================
# 1. Загрузка корректного профиля (ТЗ §9.1)
# ===========================================================================

def test_baseline_profile_resolves():
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    assert isinstance(resolved, ResolvedProfile)
    assert resolved.profile_id == "BASELINE"
    assert resolved.profile_version == "1.0.0"
    assert set(resolved.parameters.keys()) == set(ALL_PARAMETER_KEYS)


def test_baseline_values_exact_vs_accepted_config():
    """BASELINE = ТОЧНЫЕ значения принятой канонической конфигурации
    Stage E (make_engine_config в tests/stage_e_tools.py)."""
    from tests.stage_e_tools import make_engine_config
    accepted = make_engine_config()
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    engine = resolved.to_engine_config()
    assert engine.config_sha256() == accepted.config_sha256()
    assert engine.canonical_dict() == accepted.canonical_dict()


def test_resolved_snapshot_is_deeply_immutable():
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    with pytest.raises(Exception):
        resolved.profile_id = "OTHER"
    with pytest.raises(Exception):
        resolved.parameters["stop_loss_fraction"] = 0.9
    # Объявление в реестре тоже защищено: изменение источника не
    # меняет зарегистрированное объявление.
    params = _baseline_params()
    definition = ProfileDefinition("SRC_MUT", "1.0.0", params)
    params["stop_loss_fraction"] = 0.99
    assert definition.parameters["stop_loss_fraction"] == 0.02


# ===========================================================================
# 2. Переключение между двумя тестовыми профилями (ТЗ §9.2)
# ===========================================================================

def _register_test_profile(registry, profile_id, stop):
    """Тестовый профиль с синтетическим значением (ТОЛЬКО тесты;
    в поставляемый реестр не входит, рекомендацией не является)."""
    definition = ProfileDefinition(
        profile_id=profile_id,
        profile_version="9.9.9-test",
        parameters=_baseline_params(stop_loss_fraction=stop),
        description="TEST-ONLY synthetic profile (Stage G switching test)")
    registry.register(definition)
    return definition


def test_switching_between_two_test_profiles():
    registry = sp.ProfileRegistry()
    registry.register(sp.BASELINE_PROFILE)
    _register_test_profile(registry, "TEST_TIGHT_STOP", 0.01)
    a = sp.resolve_profile("BASELINE", registry, activated_at_utc=FIXED_TS)
    b = sp.resolve_profile("TEST_TIGHT_STOP", registry,
                           activated_at_utc=FIXED_TS)
    assert a.profile_id != b.profile_id
    assert a.profile_hash != b.profile_hash
    assert a.resolved_config_hash != b.resolved_config_hash
    assert b.parameters["stop_loss_fraction"] == 0.01
    # Переключение активного идентификатора (константа модуля) через
    # monkeypatch-эквивалент: активное разрешение следует идентификатору.
    import strategy_profiles.resolver as resolver_mod
    original = resolver_mod.ACTIVE_STRATEGY_PROFILE
    try:
        resolver_mod.ACTIVE_STRATEGY_PROFILE = "TEST_TIGHT_STOP"
        active = sp.resolve_active_profile(registry,
                                           activated_at_utc=FIXED_TS)
        assert active.profile_id == "TEST_TIGHT_STOP"
    finally:
        resolver_mod.ACTIVE_STRATEGY_PROFILE = original


# ===========================================================================
# 3–7. Отказы запуска: неизвестный профиль, неполнота, типы, значения,
#      несовместимость (ТЗ §9.3–9.7, §5)
# ===========================================================================

def test_unknown_profile_id_rejected_no_fallback():
    registry = sp.ProfileRegistry()
    registry.register(sp.BASELINE_PROFILE)
    with pytest.raises(UnknownProfileError) as exc:
        sp.resolve_profile("DOES_NOT_EXIST", registry,
                           activated_at_utc=FIXED_TS)
    assert "fallback" in str(exc.value).lower() or "FALLBACK" in \
        str(exc.value) or "ЗАПРЕЩЁН" in str(exc.value)


def test_missing_required_parameter_rejected():
    registry = sp.ProfileRegistry()
    broken = _baseline_params()
    del broken["stop_loss_fraction"]
    registry.register(ProfileDefinition("BROKEN_MISSING", "1.0.0", broken))
    with pytest.raises(ProfileValidationError) as exc:
        sp.resolve_profile("BROKEN_MISSING", registry,
                           activated_at_utc=FIXED_TS)
    assert "stop_loss_fraction" in str(exc.value)


def test_wrong_parameter_type_rejected():
    registry = sp.ProfileRegistry()
    cases = [
        _baseline_params(stop_loss_fraction="0.02"),      # str вместо float
        _baseline_params(risk_per_trade_fraction=True),   # bool НЕ число
        _baseline_params(lot_size=10.0),                  # float вместо int
        _baseline_params(initial_cash="100000"),          # str вместо числа
        _baseline_params(expected_candle_interval_seconds=60.0),
        _baseline_params(gap_policy=["REPORT"]),          # список
        _baseline_params(figi=12345),                     # int вместо str
    ]
    for i, params in enumerate(cases):
        registry.register(ProfileDefinition(f"BROKEN_TYPE_{i}", "1.0.0",
                                           params))
        with pytest.raises(ProfileValidationError):
            sp.resolve_profile(f"BROKEN_TYPE_{i}", registry,
                               activated_at_utc=FIXED_TS)


def test_invalid_value_rejected():
    registry = sp.ProfileRegistry()
    cases = [
        _baseline_params(stop_loss_fraction=0.0),        # нулевой стоп
        _baseline_params(stop_loss_fraction=-0.02),      # отрицательный
        _baseline_params(risk_per_trade_fraction=1.5),   # вне (0; 1] (D)
        _baseline_params(commission_rate=1.0),           # вне [0; 1)
        _baseline_params(commission_rate=-0.001),
        _baseline_params(initial_cash=0.0),              # нулевой капитал
        _baseline_params(lot_size=0),
        _baseline_params(lot_size=-10),
        _baseline_params(contract_multiplier=0.0),
        _baseline_params(expected_candle_interval_seconds=0),
        _baseline_params(expected_candle_interval_seconds=-60),
        _baseline_params(gap_policy="SILENT"),           # недопустимый
        _baseline_params(gap_policy="report"),           # регистр значим
        _baseline_params(figi=""),                       # пустой инструмент
        _baseline_params(figi="   "),
        _baseline_params(ticker=""),
        _baseline_params(take_profit_fraction=0.0),
        _baseline_params(take_profit_fraction=2.0),
    ]
    registry.register(sp.BASELINE_PROFILE)
    for i, params in enumerate(cases):
        registry.register(ProfileDefinition(f"BROKEN_VALUE_{i}", "1.0.0",
                                           params))
        with pytest.raises(ProfileValidationError):
            sp.resolve_profile(f"BROKEN_VALUE_{i}", registry,
                               activated_at_utc=FIXED_TS)


def test_valid_take_profit_none_and_values_accepted():
    """Граничные ЯВНЫЕ решения (None TP, REPORT/STRICT, [0;1) издержки)
    валидны и проходят принятый конструктор."""
    registry = sp.ProfileRegistry()
    variants = [
        _baseline_params(take_profit_fraction=None),
        _baseline_params(take_profit_fraction=1.0),
        _baseline_params(stop_loss_fraction=1.0),  # граница (0; 1] Stage E
        _baseline_params(gap_policy="STRICT"),
        _baseline_params(expected_candle_interval_seconds=3600),
        _baseline_params(commission_rate=0.0, slippage_rate=0.0),
    ]
    for i, params in enumerate(variants):
        registry.register(ProfileDefinition(f"EDGE_OK_{i}", "1.0.0", params))
        resolved = sp.resolve_profile(f"EDGE_OK_{i}", registry,
                                      activated_at_utc=FIXED_TS)
        assert resolved.parameters == params


def test_incompatible_configuration_rejected_by_consistency_gate(monkeypatch):
    """Несовместимая конфигурация -> отказ запуска (ТЗ §9.7, §5).

    Путь несовместимости: fingerprint разрешённого набора не совпал с
    config_sha256() принятой конструктором EngineConfig — резолвер
    ОБЯЗАН отказать (никакой частичной загрузки, никакой подмены).
    Симуляция повреждённой канонизации — подмена fingerprint'а.
    """
    registry = sp.ProfileRegistry()
    registry.register(sp.BASELINE_PROFILE)
    import strategy_profiles.resolver as resolver_mod
    monkeypatch.setattr(resolver_mod, "resolved_config_hash",
                        lambda params: "0" * 64)
    with pytest.raises(ProfileCompatibilityError):
        resolver_mod.resolve_profile("BASELINE", registry,
                                     activated_at_utc=FIXED_TS)


def test_unknown_schema_version_rejected():
    with pytest.raises(ProfileValidationError):
        sp.validate_schema_version("strategy_profile_v0")
    with pytest.raises(ProfileValidationError):
        sp.validate_schema_version("risk_policy_v1")


# ===========================================================================
# 8. Детерминированность resolved snapshot + 9. стабильность +
#    10. различие fingerprint (ТЗ §9.8–9.10)
# ===========================================================================

def test_fingerprint_deterministic_and_stable():
    a = sp.resolve_profile("BASELINE", activated_at_utc="2026-01-01T00:00:00+00:00")
    b = sp.resolve_profile("BASELINE", activated_at_utc="2027-06-15T18:30:00+00:00")
    # activated_at_utc НЕ входит в fingerprint: разные метки —
    # одинаковые хеши.
    assert a.activated_at_utc != b.activated_at_utc
    assert a.profile_hash == b.profile_hash
    assert a.resolved_config_hash == b.resolved_config_hash
    assert a.parameters == b.parameters
    assert (a.profile_id, a.profile_version, a.profile_hash,
            a.resolved_config_hash, dict(a.parameters)) == \
        (b.profile_id, b.profile_version, b.profile_hash,
         b.resolved_config_hash, dict(b.parameters))


def test_fingerprint_changes_on_any_parameter_change():
    base = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    registry = sp.ProfileRegistry()
    for key in ALL_PARAMETER_KEYS:
        original = sp.BASELINE_PROFILE.parameters[key]
        if key == "take_profit_fraction":
            mutated = 0.04                      # None -> значение
        elif key == "gap_policy":
            mutated = "STRICT"
        elif key == "expected_candle_interval_seconds":
            mutated = 60                        # None -> значение
        elif isinstance(original, float):
            mutated = original * 2
        elif isinstance(original, int):
            mutated = original + 1
        elif isinstance(original, str):
            mutated = original + "_M"
        else:
            raise AssertionError(f"непокрытый тип: {key}")
        registry = sp.ProfileRegistry()
        registry.register(ProfileDefinition(
            profile_id=f"MUT_{key.upper()}", profile_version="1.0.0",
            parameters=_baseline_params(**{key: mutated})))
        resolved = sp.resolve_profile(f"MUT_{key.upper()}", registry,
                                      activated_at_utc=FIXED_TS)
        assert resolved.profile_hash != base.profile_hash, key
        assert resolved.resolved_config_hash != base.resolved_config_hash, \
            key


def test_resolved_config_hash_equals_engine_config_sha():
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    engine = resolved.to_engine_config()
    assert resolved.resolved_config_hash == engine.config_sha256()


# ===========================================================================
# 11. Невозможность частичного применения + 12. ошибка не уничтожает
#     предыдущую конфигурацию (ТЗ §9.11–9.12)
# ===========================================================================

def test_no_partial_application_on_resolution_error():
    registry = sp.ProfileRegistry()
    registry.register(sp.BASELINE_PROFILE)
    # Сначала успешное разрешение — «текущая рабочая конфигурация».
    working = sp.resolve_profile("BASELINE", registry,
                                 activated_at_utc=FIXED_TS)
    engine_before = working.to_engine_config()
    # Повреждённое объявление в реестре.
    registry.register(ProfileDefinition(
        "BROKEN_HALF", "1.0.0",
        _baseline_params(stop_loss_fraction="0.02")))  # тип неверен
    with pytest.raises(ProfileValidationError):
        sp.resolve_profile("BROKEN_HALF", registry,
                           activated_at_utc=FIXED_TS)
    # Ни частичного снимка, ни мутирования рабочего состояния:
    assert working.profile_id == "BASELINE"
    assert working.to_engine_config().config_sha256() \
        == engine_before.config_sha256()
    assert registry.get("BROKEN_HALF") is not None  # объявление на месте


def test_resolution_error_preserves_previous_config_objects():
    working = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    engine = working.to_engine_config()
    snapshot = engine.canonical_dict()
    for bad in ["", "   ", "baseline", "BASELINE2", "BASE LINE"]:
        with pytest.raises(ProfileError):
            sp.resolve_profile(bad, activated_at_utc=FIXED_TS)
    assert engine.canonical_dict() == snapshot
    assert working.resolved_config_hash == engine.config_sha256()


# ===========================================================================
# Дополнительно: отсутствие скрытых fallback (ТЗ §9)
# ===========================================================================

def test_no_hidden_fallback_when_active_profile_corrupt():
    """Повреждённый АКТИВНЫЙ профиль -> отказ, а не подмена BASELINE."""
    registry = sp.ProfileRegistry()
    registry.register(sp.BASELINE_PROFILE)
    registry.register(ProfileDefinition(
        "ACTIVE_BROKEN", "1.0.0",
        _baseline_params(risk_per_trade_fraction="oops")))
    import strategy_profiles.resolver as resolver_mod
    original = resolver_mod.ACTIVE_STRATEGY_PROFILE
    try:
        resolver_mod.ACTIVE_STRATEGY_PROFILE = "ACTIVE_BROKEN"
        with pytest.raises(ProfileValidationError):
            sp.resolve_active_profile(registry, activated_at_utc=FIXED_TS)
        # Никакого тихого переключения на BASELINE не произошло.
        assert resolver_mod.ACTIVE_STRATEGY_PROFILE == "ACTIVE_BROKEN"
    finally:
        resolver_mod.ACTIVE_STRATEGY_PROFILE = original


def test_no_environment_override_channel():
    """Переменные окружения НЕ читаются (скрытые каналы запрещены)."""
    import importlib
    import os
    import strategy_profiles.resolver as resolver_mod
    original = resolver_mod.ACTIVE_STRATEGY_PROFILE
    env_key = "ACTIVE_STRATEGY_PROFILE_TEST_PROBE"
    try:
        os.environ[env_key] = "DOES_NOT_EXIST"
        os.environ["ACTIVE_STRATEGY_PROFILE"] = "DOES_NOT_EXIST"
        importlib.reload(resolver_mod)
        # После перезагрузки модуля константа не взялась из окружения.
        assert resolver_mod.ACTIVE_STRATEGY_PROFILE == original
        resolved = resolver_mod.resolve_active_profile(
            activated_at_utc=FIXED_TS)
        assert resolved.profile_id == "BASELINE"
    finally:
        os.environ.pop(env_key, None)
        os.environ.pop("ACTIVE_STRATEGY_PROFILE", None)
        importlib.reload(resolver_mod)


def test_registry_refuses_duplicate_and_foreign_objects():
    registry = sp.ProfileRegistry()
    registry.register(sp.BASELINE_PROFILE)
    with pytest.raises(RegistryIntegrityError):
        registry.register(sp.BASELINE_PROFILE)
    with pytest.raises(RegistryIntegrityError):
        registry.register("BASELINE")  # не ProfileDefinition


def test_profile_error_hierarchy_is_fail_closed():
    for error in (ProfileStructureError, ProfileValidationError,
                  ProfileCompatibilityError, UnknownProfileError,
                  RegistryIntegrityError):
        assert issubclass(error, ProfileError)
    assert issubclass(ProfileError, Exception)


def test_baseline_module_constant_is_baseline():
    """Поставляемое значение ACTIVE_STRATEGY_PROFILE = 'BASELINE' (§8):
    единственный исходный профиль; FORCE_TRADE отсутствует (§1, §8)."""
    import strategy_profiles.resolver as resolver_mod
    assert resolver_mod.ACTIVE_STRATEGY_PROFILE == "BASELINE"
    assert sp.DEFAULT_REGISTRY.known_profile_ids() == ("BASELINE",)
    all_ids = str(sp.DEFAULT_REGISTRY.known_profile_ids())
    assert "FORCE_TRADE" not in all_ids
    # и в объявлении baseline нет FORCE_TRADE-значений
    assert "FORCE_TRADE" not in str(sp.BASELINE_PROFILE.parameters)


def test_profile_definition_structure_validation():
    for bad_id in ("", "lower", "WITH SPACE", "БАЗОВЫЙ", "A" * 65):
        with pytest.raises(ProfileStructureError):
            ProfileDefinition(bad_id, "1.0.0", _baseline_params())
    for bad_version in ("", "v/1", "1 0"):
        with pytest.raises(ProfileStructureError):
            ProfileDefinition("ID_OK", bad_version, _baseline_params())
    with pytest.raises(ProfileStructureError):
        ProfileDefinition("ID_OK", "1.0.0", "not-a-mapping")
    with pytest.raises(ProfileStructureError):
        ProfileDefinition("ID_OK", "1.0.0", _baseline_params(),
                          description=None)

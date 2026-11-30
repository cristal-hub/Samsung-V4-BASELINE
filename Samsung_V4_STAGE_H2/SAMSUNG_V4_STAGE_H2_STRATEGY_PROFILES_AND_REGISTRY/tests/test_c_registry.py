# tests/test_c_registry.py
# SAMSUNG V4 — STAGE H.2. Группа C: Registry tests (ТЗ §12.C).
#   регистрация блока; повторная регистрация; конфликт версий;
#   неизвестный блок; корректность статусов; запрет ложного
#   ENGINE_SUPPORTED.

import copy

import pytest

from block_registry import (
    BLOCK_CONTRACT_VERSION,
    BlockFamily,
    BlockRegistration,
    BlockRegistry,
    BlockStatus,
    EngineEndorsement,
    initial_catalog_mapping,
    initial_catalog_sha256,
    load_catalog_document,
    load_catalog_into_registry,
    register_initial_catalog,
)
from validators.errors import RegistryError


@pytest.fixture()
def freg():
    """Реестр с начальным каталогом + разрешёнными fixture-записями
    (тесты механизмов реестра выполняются в отдельном контуре)."""
    reg = BlockRegistry(allow_fixtures=True)
    register_initial_catalog(reg)
    return reg

FIXTURE_BLOCK = {
    "block_id": "test_constant_filter",
    "block_version": "1.0.0",
    "family": "entry_confirmation",
    "purpose": "Тестовая fixture: всегда возвращает один и тот же "
               "детерминированный исход (проверка механизмов реестра; "
               "НЕ торговая модель)",
    "inputs": [],
    "outputs": ["fixture_result"],
    "param_specs": [{"name": "fixture_flag", "param_type": "bool",
                     "required": True, "default": True,
                     "description": "Тестовый флаг"}],
    "required_history_hint": 0,
    "stateful": False,
    "state_requirements": [],
    "historical_engine_compatibility": {
        "supported": False, "engines": [], "notes": "fixture H.2"},
    "usage_constraints": ["только в тестах Stage H.2"],
    "contract_version": "block_contract_v1",
    "status": "REGISTERED",
    "fixture": True,
}


def test_register_new_block(freg):
    loaded = freg.register(dict(FIXTURE_BLOCK), catalog_version="x1")
    assert loaded.block_id == "test_constant_filter"
    assert freg.get("test_constant_filter", "1.0.0") is loaded
    assert freg.count() == 31 + 1


def test_duplicate_registration_rejected(freg):
    freg.register(dict(FIXTURE_BLOCK))
    with pytest.raises(RegistryError, match="повторная регистрация"):
        freg.register(dict(FIXTURE_BLOCK))


def test_same_block_id_different_versions_allowed(freg):
    v2 = dict(FIXTURE_BLOCK, block_version="2.0.0")
    freg.register(dict(FIXTURE_BLOCK))
    freg.register(v2)
    assert freg.versions_of("test_constant_filter") == \
        ("1.0.0", "2.0.0")


def test_unknown_block_rejected(registry):
    with pytest.raises(RegistryError, match="неизвестный блок"):
        registry.require("ghost_block", "1.0.0")


def test_unknown_version_rejected(registry):
    with pytest.raises(RegistryError, match="неизвестный блок или версия"):
        registry.require("ema", "9.9.9")


def test_initial_catalog_content(registry):
    """Начальный каталог: 31 блок ТЗ §6, все SPECIFIED, 8 семейств."""
    loaded = registry.block_ids()
    assert len(loaded) == 31
    expected_ids = {
        "ema", "sma", "ma_slope", "adx_regime", "trend_structure",
        "macd", "rsi", "roc", "stochastic",
        "atr", "bollinger", "bb_width",
        "donchian", "local_high_low",
        "relative_volume", "obv", "turnover",
        "and_group", "or_group", "mandatory_set", "entry_veto",
        "close_candle_confirmation",
        "initial_stop", "fixed_target", "atr_stop", "trailing_stop",
        "break_even", "partial_close", "time_exit",
        "risk_per_trade", "exposure_limit",
    }
    assert set(loaded) == expected_ids
    for entry in registry.entries():
        assert entry.status is BlockStatus.SPECIFIED
        assert entry.contract_version == BLOCK_CONTRACT_VERSION
        assert entry.engine_supported is False
    families = {entry.family for entry in registry.entries()}
    assert families == set(BlockFamily)
    # состояние задокументировано явно (ТЗ §11)
    adx = registry.require("adx_regime", "1.0.0")
    assert adx.stateful is True and adx.state_requirements
    ema = registry.require("ema", "1.0.0")
    assert ema.stateful is False and not ema.state_requirements


def test_catalog_sha256_deterministic():
    first = initial_catalog_sha256()
    second = initial_catalog_sha256()
    assert first == second


def test_registry_catalog_sha_changes_with_content(freg):
    before = freg.catalog_sha256()
    freg.register(dict(FIXTURE_BLOCK))
    assert freg.catalog_sha256() != before


def test_false_engine_supported_rejected(freg):
    """ENGINE_SUPPORTED без endorsements — отказ (ТЗ §6)."""
    fake = dict(FIXTURE_BLOCK, status="ENGINE_SUPPORTED",
                historical_engine_compatibility={
                    "supported": True, "engines": ["historical_stage_e"],
                    "notes": "просто заявлено"})
    with pytest.raises(RegistryError, match="ENGINE_SUPPORTED"):
        freg.register(fake)


def test_engine_supported_requires_endorsement_for_each_engine(freg):
    freg.register(dict(FIXTURE_BLOCK))
    fake = dict(FIXTURE_BLOCK, status="ENGINE_SUPPORTED",
                implementation_ref="tests.fixtures.synthetic_impl",
                historical_engine_compatibility={
                    "supported": True, "engines": ["engine_a", "engine_b"],
                    "notes": ""})
    endorsement = EngineEndorsement(
        engine_id="engine_a", endorsement_ref="test#1",
        endorsed_by="tester", endorsed_at_utc="2026-11-30T00:00:00Z")
    with pytest.raises(RegistryError, match="не подтверждены"):
        freg.promote(fake, endorsements=[endorsement])


def test_engine_supported_with_full_endorsement_mechanism(freg):
    """МЕХАНИЗМ (не факт): только для подтверждённых engine_id.

    В Stage H.2 НИ ОДНОГО реального ENGINE_SUPPORTED не существует —
    тест демонстрирует, что статус присваивается ТОЛЬКО при наличии
    записи-подтверждения конкретного движка.
    """
    freg.register(dict(FIXTURE_BLOCK))
    promoted = dict(FIXTURE_BLOCK, status="ENGINE_SUPPORTED",
                    implementation_ref="tests.fixtures.synthetic_impl",
                    historical_engine_compatibility={
                        "supported": True, "engines": ["synthetic_test_engine"],
                        "notes": "синтетическое подтверждение для теста "
                                 "МЕХАНИЗМА статусов; не является реальной "
                                 "поддержкой движка"})
    endorsement = EngineEndorsement(
        engine_id="synthetic_test_engine",
        endorsement_ref="test_c#endorsement_mechanism",
        endorsed_by="h2-tests",
        endorsed_at_utc="2026-11-30T00:00:00Z")
    result = freg.promote(promoted, endorsements=[endorsement])
    assert result.status is BlockStatus.ENGINE_SUPPORTED
    assert freg.require(
        "test_constant_filter", "1.0.0").engine_ids == \
        ("synthetic_test_engine",)


NONFIXTURE_BLOCK = dict(FIXTURE_BLOCK, block_id="test_promotable",
                        fixture=False)


def test_promote_requires_existing_entry(freg):
    with pytest.raises(RegistryError, match="promote без"):
        freg.promote(dict(NONFIXTURE_BLOCK))


def test_promote_monotonic_only(freg):
    freg.register(dict(NONFIXTURE_BLOCK))
    same = dict(NONFIXTURE_BLOCK)
    with pytest.raises(RegistryError, match="МОНОТОННОЕ"):
        freg.promote(same)  # REGISTERED -> REGISTERED запрещено
    downgraded = dict(NONFIXTURE_BLOCK, status="SPECIFIED")
    with pytest.raises(RegistryError, match="МОНОТОННОЕ"):
        freg.promote(downgraded)


def test_promote_with_contract_change_rejected(freg):
    """Изменение контракта через promote запрещено: новая версия блока."""
    freg.register(dict(NONFIXTURE_BLOCK))
    changed = dict(NONFIXTURE_BLOCK, status="IMPLEMENTED",
                   implementation_ref="tests.fixtures.tcf",
                   param_specs=[{"name": "fixture_flag",
                                 "param_type": "bool", "required": True,
                                 "default": True,
                                 "description": "ИЗМЕНЁН"}])
    with pytest.raises(RegistryError, match="изменённым контрактом"):
        freg.promote(changed)


def test_promote_to_implemented_requires_implementation_ref(freg):
    freg.register(dict(NONFIXTURE_BLOCK))
    no_ref = dict(NONFIXTURE_BLOCK, status="IMPLEMENTED")
    with pytest.raises(RegistryError, match="implementation_ref"):
        freg.promote(no_ref)


def test_supported_true_requires_engine_supported_status():
    bad = dict(FIXTURE_BLOCK, status="REGISTERED",
               historical_engine_compatibility={
                   "supported": True, "engines": ["historical_stage_e"],
                   "notes": "несогласованно"})
    with pytest.raises(RegistryError, match="ENGINE_SUPPORTED"):
        BlockRegistration.from_mapping(bad)


def test_stateful_requires_requirements():
    bad = dict(FIXTURE_BLOCK, stateful=True, state_requirements=[])
    with pytest.raises(RegistryError, match="state_requirements"):
        BlockRegistration.from_mapping(bad)
    also_bad = dict(FIXTURE_BLOCK, stateful=False,
                    state_requirements=["state_x"])
    with pytest.raises(RegistryError, match="противоречивая запись"):
        BlockRegistration.from_mapping(also_bad)


def test_fixture_gating(registry):
    """fixture-записи не попадают в рабочий реестр (allow_fixtures=False)."""
    with pytest.raises(RegistryError, match="allow_fixtures"):
        registry.register(dict(FIXTURE_BLOCK))
    test_registry = BlockRegistry(allow_fixtures=True)
    test_registry.register(dict(FIXTURE_BLOCK))
    assert test_registry.get("test_constant_filter", "1.0.0") is not None


def test_fixture_cannot_be_specified():
    bad = dict(FIXTURE_BLOCK, status="SPECIFIED")
    with pytest.raises(RegistryError, match="fixture"):
        BlockRegistration.from_mapping(bad)


def test_catalog_schema_version_enforced():
    catalog = initial_catalog_mapping()
    mutated = copy.deepcopy(catalog)
    mutated["schema_version"] = "block_catalog_v2"
    with pytest.raises(RegistryError, match="schema_version"):
        load_catalog_document(mutated)


def test_catalog_unknown_kind_rejected():
    catalog = initial_catalog_mapping()
    mutated = copy.deepcopy(catalog)
    mutated["catalog_kind"] = "production_catalog"
    with pytest.raises(RegistryError, match="catalog_kind"):
        load_catalog_document(mutated)


def test_catalog_unknown_key_rejected():
    catalog = initial_catalog_mapping()
    mutated = copy.deepcopy(catalog)
    mutated["extra"] = True
    with pytest.raises(RegistryError, match="неизвестные ключи"):
        load_catalog_document(mutated)


def test_load_catalog_into_registry_twice_rejected():
    catalog = initial_catalog_mapping()
    reg = BlockRegistry()
    load_catalog_into_registry(catalog, reg)
    with pytest.raises(RegistryError, match="повторная регистрация"):
        load_catalog_into_registry(catalog, reg)


def test_catalog_version_recorded(registry):
    assert registry.catalog_versions() == ("block_catalog_initial_v1",)


def test_unknown_entry_key_rejected():
    bad = dict(FIXTURE_BLOCK, surprise=True)
    with pytest.raises(RegistryError, match="неизвестные ключи"):
        BlockRegistration.from_mapping(bad)


def test_registry_get_returns_none_for_unknown(registry):
    assert registry.get("ghost", "1.0.0") is None

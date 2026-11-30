# tests/test_e_registry.py
# SAMSUNG V4 — STAGE H.3. Executive Block Registry (ТЗ H.3 §8, §15).
#
# Проверяются РЕАЛЬНЫЕ эффекты:
#   * поддерживаемый блок исполняется; неподдерживаемый — отказ;
#   * SPECIFIED ONLY блоки НЕ исполняются и не получают реализаций;
#   * несовместимая версия / отсутствие реализации — UnsupportedBlock;
#   * несовместимость реализации со спецификацией — отказ регистрации;
#   * начальный каталог H.2 (31 блок) остаётся SPECIFIED ONLY.

import pytest

from validators.errors import DefinitionError, RegistryError

from block_registry import (
    BlockRegistry,
    load_catalog_document,
    load_catalog_into_registry,
    register_initial_catalog,
)
from parameter_profiles import ParameterProfile
from parameter_profiles.validate import validate_profile
from strategy_definitions import DefinitionDocument
from strategy_passports.builder import build_passport
from strategy_runtime import (
    ExecutiveBlockRegistrationError,
    ExecutiveBlockRegistry,
    UnsupportedBlock,
)
from dataclasses import replace as dc_replace

from runtime_test_blocks import RUNTIME_TEST_EXECUTORS
from runtime_test_blocks.technical import CONST_OUTPUT_EXECUTOR

from h3_test_fixtures import (
    CANONICAL_DEFINITION_H2,
    RUNTIME_FIXTURE_CATALOG,
    RUNTIME_TEST_DEFINITION,
    RUNTIME_TEST_PARAMS,
    make_profile_mapping,
)


def _block_registry_entry(block_id, block_version="1.0.0", *,
                          family="entry_confirmation", purpose="тест",
                          outputs=("value",), param_specs=(),
                          stateful=False, state_requirements=(),
                          status="REGISTERED", fixture=False,
                          implementation_ref=None):
    return {
        "block_id": block_id,
        "block_version": block_version,
        "family": family,
        "purpose": purpose,
        "inputs": [],
        "outputs": list(outputs),
        "param_specs": list(param_specs),
        "required_history_hint": 0,
        "stateful": stateful,
        "state_requirements": list(state_requirements),
        "historical_engine_compatibility": {
            "supported": False,
            "engines": [],
            "notes": "тестовая запись реестра спецификаций",
        },
        "usage_constraints": ["TEST_ONLY"],
        "contract_version": "block_contract_v1",
        "status": status,
        "fixture": fixture,
        "implementation_ref": implementation_ref,
    }


def _build_artifacts(spec_registry, definition_mapping, params):
    """Definition + валидированный профиль + паспорт под один реестр."""
    document = DefinitionDocument.from_mapping(definition_mapping)
    profile_mapping = make_profile_mapping(params=dict(params),
                                           strategy_id=document.strategy_id,
                                           strategy_version=document.strategy_version)
    validated = validate_profile(
        ParameterProfile.from_mapping(profile_mapping), document,
        spec_registry)
    passport = build_passport(document, spec_registry)
    return document, validated.profile, passport


# --- реестр спецификаций: ограничение H.2 сохраняется --------------------------

def test_initial_catalog_remains_specified_only(specification_registry):
    """31 принятый блок H.2 остаются SPECIFIED ONLY (ТЗ H.3 §8/§16.10)."""
    registry = BlockRegistry()
    registered = register_initial_catalog(registry)
    assert len(registered) == 31
    for entry in registry.entries():
        assert entry.status.value == "SPECIFIED"
        assert entry.fixture is False
    assert registry.get("adx_regime", "1.0.0").status.value == "SPECIFIED"
    assert registry.get("macd", "1.0.0").status.value == "SPECIFIED"


def test_fixture_catalog_requires_allow_fixtures():
    registry = BlockRegistry()  # allow_fixtures=False (по умолчанию)
    with pytest.raises(RegistryError):
        load_catalog_into_registry(
            load_catalog_document(RUNTIME_FIXTURE_CATALOG), registry)
    registry_safe = BlockRegistry(allow_fixtures=True)
    ids = load_catalog_into_registry(
        load_catalog_document(RUNTIME_FIXTURE_CATALOG), registry_safe)
    assert ids == ["test_const_output", "test_linear_counter",
                   "test_last_price_delta"]
    for entry in registry_safe.entries():
        if entry.block_id.startswith("test_"):
            assert entry.fixture is True
            assert entry.status.value == "REGISTERED"
            assert entry.implementation_ref


# --- регистрация реализаций ----------------------------------------------------

def test_supported_block_registration_and_execution(executive_registry):
    assert executive_registry.count() == 3
    executor = executive_registry.require("test_linear_counter", "1.0.0")
    assert executor.stateful is True
    assert set(executor.outputs) == {"count", "linear_value"}


def test_executor_without_specification_rejected(specification_registry):
    from strategy_runtime.blocks import BlockExecutor
    phantom = BlockExecutor(
        block_id="phantom_block", block_version="1.0.0",
        outputs=("value",), param_names=("value",), stateful=False,
        execute=lambda context: None)
    registry = ExecutiveBlockRegistry()
    with pytest.raises(UnsupportedBlock):
        registry.register(phantom,
                          specification_registry=specification_registry)


def test_specified_only_block_cannot_get_executor(specification_registry):
    """Ядро ограничения H.2: SPECIFIED ONLY блоки не исполняются."""
    executor_for_adx = dc_replace(CONST_OUTPUT_EXECUTOR,
                                  block_id="adx_regime")
    registry = ExecutiveBlockRegistry()
    with pytest.raises(UnsupportedBlock) as excinfo:
        registry.register(executor_for_adx,
                          specification_registry=specification_registry)
    assert "SPECIFIED" in str(excinfo.value)


def test_registered_non_fixture_block_cannot_get_executor():
    """REGISTERED без fixture/implementation_ref — реализации нет."""
    registry_spec = BlockRegistry(allow_fixtures=False)
    registry_spec.register(_block_registry_entry("declared_only_block"))
    executor = dc_replace(CONST_OUTPUT_EXECUTOR,
                          block_id="declared_only_block")
    executive = ExecutiveBlockRegistry()
    with pytest.raises(UnsupportedBlock):
        executive.register(executor, specification_registry=registry_spec)


def test_duplicate_executor_registration_rejected(executive_registry,
                                                  specification_registry):
    with pytest.raises(ExecutiveBlockRegistrationError):
        executive_registry.register(
            CONST_OUTPUT_EXECUTOR,
            specification_registry=specification_registry)


def test_stateful_mismatch_rejected(specification_registry):
    mismatched = dc_replace(CONST_OUTPUT_EXECUTOR, stateful=True)
    registry = ExecutiveBlockRegistry()
    with pytest.raises(ExecutiveBlockRegistrationError):
        registry.register(mismatched,
                          specification_registry=specification_registry)


def test_undeclared_outputs_rejected(specification_registry):
    rogue = dc_replace(CONST_OUTPUT_EXECUTOR,
                       outputs=("value", "undeclared_output"))
    registry = ExecutiveBlockRegistry()
    with pytest.raises(ExecutiveBlockRegistrationError):
        registry.register(rogue,
                          specification_registry=specification_registry)


def test_undeclared_params_rejected(specification_registry):
    rogue = dc_replace(CONST_OUTPUT_EXECUTOR,
                       param_names=("value", "rogue_param"))
    registry = ExecutiveBlockRegistry()
    with pytest.raises(ExecutiveBlockRegistrationError):
        registry.register(rogue,
                          specification_registry=specification_registry)


def test_stateful_executor_without_initial_state_rejected(
        specification_registry):
    from runtime_test_blocks.technical import LINEAR_COUNTER_EXECUTOR
    broken = dc_replace(LINEAR_COUNTER_EXECUTOR, initial_state=None)
    registry = ExecutiveBlockRegistry()
    with pytest.raises(ExecutiveBlockRegistrationError):
        registry.register(broken,
                          specification_registry=specification_registry)


# --- создание экземпляра: исполнимость блоков ------------------------------------

def test_real_strategy_definition_refused_as_unsupported(
        manager, specification_registry, executive_registry):
    """Канонический H.2 definition (5 реальных SPECIFIED блоков) НЕ
    исполняется: ни один блок не имеет реализации. SPECIFIED ONLY
    остаются SPECIFIED ONLY (ТЗ H.3 §16.9/§16.10)."""
    document = DefinitionDocument.from_mapping(CANONICAL_DEFINITION_H2)
    h2_params = {
        "trend_filter.adx_period": 14,
        "trend_filter.trend_threshold": 25.0,
        "trend_filter.hysteresis_candles": 2,
        "momentum.fast_period": 12,
        "momentum.slow_period": 26,
        "momentum.signal_period": 9,
        "vol_filter.window": 20,
        "vol_filter.spike_factor": 1.5,
        "entry_histogram_min": 0.0,
        "exit_stop.stop_fraction": 0.02,
        "risk_budget.risk_fraction": 0.01,
    }
    profile_mapping = make_profile_mapping(
        params=h2_params, strategy_id="user_trend_example")
    validated = validate_profile(
        ParameterProfile.from_mapping(profile_mapping), document,
        specification_registry)
    passport = build_passport(document, specification_registry)
    with pytest.raises(UnsupportedBlock) as excinfo:
        manager.create_instance(
            definition=document, profile=validated.profile,
            passport=passport,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")
    assert "не зарегистрирована" in str(excinfo.value)
    assert "adx_regime" in str(excinfo.value)


def test_definition_with_unregistered_spec_version_refused():
    """H.2 fail-closed сохраняется: definition, ссылающийся на
    незарегистрированную версию блока, не проходит даже сборку паспорта."""
    registry_spec = BlockRegistry(allow_fixtures=True)
    register_initial_catalog(registry_spec)
    load_catalog_into_registry(
        load_catalog_document(RUNTIME_FIXTURE_CATALOG), registry_spec)
    mapping = dict(RUNTIME_TEST_DEFINITION)
    mapping["strategy_id"] = "runtime_unknown_spec_version"
    mapping["name"] = "Unknown Spec Version Demo"
    mapping["blocks"] = [
        {"instance_id": "const_value", "block_id": "test_const_output",
         "block_version": "9.9.9", "role": "entry_confirmation"},
    ]
    document = DefinitionDocument.from_mapping(mapping)
    with pytest.raises(DefinitionError):
        build_passport(document, registry_spec)


def test_missing_implementation_refused(
        manager, specification_registry):
    """Спецификация fixture есть, реализации нет — UnsupportedBlock."""
    registry_spec = BlockRegistry(allow_fixtures=True)
    register_initial_catalog(registry_spec)
    load_catalog_into_registry(
        load_catalog_document(RUNTIME_FIXTURE_CATALOG), registry_spec)
    registry_spec.register(_block_registry_entry(
        "test_orphan_block", fixture=True,
        implementation_ref="runtime_test_blocks/technical.py",
        outputs=("orphan_value",),
        param_specs=[{"name": "orphan_param", "param_type": "float",
                      "required": True,
                      "description": "технический параметр"}]))
    mapping = dict(RUNTIME_TEST_DEFINITION)
    mapping["strategy_id"] = "runtime_orphan_demo"
    mapping["name"] = "Orphan Demo"
    mapping["blocks"] = [
        {"instance_id": "orphan", "block_id": "test_orphan_block",
         "block_version": "1.0.0", "role": "entry_confirmation"},
    ]
    document, profile, passport = _build_artifacts(
        registry_spec, mapping, {"orphan.orphan_param": 1.0})
    executive = ExecutiveBlockRegistry()
    for executor in RUNTIME_TEST_EXECUTORS:
        executive.register(executor, specification_registry=registry_spec)
    with pytest.raises(UnsupportedBlock):
        manager.create_instance(
            definition=document, profile=profile, passport=passport,
            specification_registry=registry_spec,
            executive_registry=executive,
            instrument_id="sber", execution_run_id="run_a")


def test_version_specific_execution_no_fuzzy_matching(
        manager, specification_registry, executive_registry):
    """Реализация привязана к КОНКРЕТНОЙ версии (block_id, block_version):
    определение с 2.0.0 того же block_id не исполняется «по префиксу»."""
    registry_spec = BlockRegistry(allow_fixtures=True)
    register_initial_catalog(registry_spec)
    load_catalog_into_registry(
        load_catalog_document(RUNTIME_FIXTURE_CATALOG), registry_spec)
    # Спецификация 2.0.0 есть (fixture), реализации 2.0.0 НЕТ.
    registry_spec.register(_block_registry_entry(
        "test_const_output", "2.0.0", fixture=True,
        implementation_ref="runtime_test_blocks/technical.py",
        outputs=("value",),
        param_specs=[{"name": "value", "param_type": "float",
                      "required": True,
                      "description": "технический параметр"}]))
    mapping = dict(RUNTIME_TEST_DEFINITION)
    mapping["strategy_id"] = "runtime_fuzzy_version_demo"
    mapping["name"] = "Fuzzy Version Demo"
    mapping["blocks"] = [
        {"instance_id": "const_value", "block_id": "test_const_output",
         "block_version": "2.0.0", "role": "entry_confirmation"},
    ]
    document, profile, passport = _build_artifacts(
        registry_spec, mapping, {"const_value.value": 3.5})
    with pytest.raises(UnsupportedBlock):
        manager.create_instance(
            definition=document, profile=profile, passport=passport,
            specification_registry=registry_spec,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")

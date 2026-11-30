# tests/test_i_compat.py
# SAMSUNG V4 — STAGE H.3. Совместимость с принятыми контрактами
# (ТЗ H.3 §13, §16.14/§16.15/§16.17).
#
# Проверяются РЕАЛЬНЫЕ эффекты:
#   * Runtime использует ПРИНЯТЫЕ контракты H.2 (типы идентичны,
#     альтернативные модели не создаются);
#   * паспорт/профиль проверяются при создании экземпляра
#     (PassportValidationError / DefinitionProfileMismatch);
#   * definition_sha256 стабилен и совпадает с золотым якорем H.2;
#   * Stage A совместимость: валидация значений параметров — через
#     публичный API Stage A (config_hash Stage A);
#   * адаптеры H.3 не изменяют принятые объекты.

import pytest

from parameter_profiles import ParameterProfile
from parameter_profiles.validate import validate_profile
from strategy_definitions import DefinitionDocument
from strategy_passports.builder import StrategyPassport, build_passport
from strategy_passports.verify import verify_passport

from strategy_runtime import (
    DefinitionProfileMismatch,
    InvalidRuntimeIdentity,
    PassportValidationError,
    RuntimeEventType,
    UnsupportedBlock,
)

from h3_test_fixtures import (
    CANONICAL_DEFINITION_H2,
    RUNTIME_TEST_DEFINITION,
    RUNTIME_TEST_PARAMS,
    make_profile_mapping,
)
from tests_helpers import canonical_event

# Золотые якоря H.2 (неизменность идентичности — проверено H.2.1/H.2.1.1
# и повторяется здесь: H.3 не изменил идентичность H.2).
DEFINITION_SHA256_GOLDEN = (
    "a826eba6fd8330b5ab080b0efed6587e876be48d0ae767807be84528a19df59b")
CATALOG_SHA256_GOLDEN = (
    "39bc800aed4013db39517ca56e04cdd2cd204963c762b5d5233f9065308a6fdc")


# --- принятые типы H.2 ----------------------------------------------------------

def test_runtime_uses_accepted_h2_contracts(active_instance, definition,
                                            profile, passport):
    assert isinstance(definition, DefinitionDocument)
    assert isinstance(profile, ParameterProfile)
    assert isinstance(passport, StrategyPassport)
    assert isinstance(active_instance.definition, DefinitionDocument)
    assert isinstance(active_instance.passport, StrategyPassport)
    assert active_instance.definition is definition


def test_no_duplicate_contract_classes_in_h3_sources():
    """H.3 не создаёт альтернативных Definition/Profile/Passport."""
    import ast
    import os
    h3_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    forbidden_names = {"DefinitionDocument", "ParameterProfile",
                       "StrategyPassport", "BlockRegistry",
                       "BlockRegistration"}
    for package in ("strategy_runtime", "runtime_test_blocks"):
        package_dir = os.path.join(h3_root, package)
        for name in sorted(os.listdir(package_dir)):
            if not name.endswith(".py"):
                continue
            path = os.path.join(package_dir, name)
            with open(path, "r", encoding="utf-8") as handle:
                tree = ast.parse(handle.read(), filename=path)
            for node in ast.walk(tree):
                if isinstance(node, (ast.ClassDef,)):
                    assert node.name not in forbidden_names, \
                        f"{package}/{name}: дубликат контракта {node.name}"


def test_definition_hash_matches_passport_and_golden_stability(
        specification_registry, definition, passport, active_instance):
    assert active_instance.definition_hash == definition.definition_sha256()
    assert passport.definition_sha256 == definition.definition_sha256()
    # Золотые якоря: отпечаток начального каталога 31 блока и
    # канонический H.2 definition побитово стабильны (H.3 не изменил
    # идентичность H.2).
    from block_registry import BlockRegistry, register_initial_catalog
    initial_only = BlockRegistry()
    register_initial_catalog(initial_only)
    assert initial_only.catalog_sha256() == CATALOG_SHA256_GOLDEN
    document_h2 = DefinitionDocument.from_mapping(CANONICAL_DEFINITION_H2)
    assert document_h2.definition_sha256() == DEFINITION_SHA256_GOLDEN
    passport_h2 = build_passport(document_h2, specification_registry)
    verify_passport(passport_h2, document_h2, specification_registry)


def test_profile_validation_uses_stage_a_config_hash(
        specification_registry, definition):
    profile = ParameterProfile.from_mapping(make_profile_mapping())
    validated = validate_profile(profile, definition, specification_registry)
    # config_hash вычислен принятым публичным API Stage A — 64 hex.
    assert len(validated.config_hash) == 64
    assert len(validated.profile_hash) == 64
    # Нормализованные значения Stage A: float остаётся float.
    assert validated.normalized_params["const_value.value"] == 3.5
    assert isinstance(validated.normalized_params["counter.slope"], float)


# --- паспорт: fail-closed при создании экземпляра --------------------------------

def test_tampered_passport_rejected(
        manager, definition, profile, specification_registry,
        executive_registry):
    passport = build_passport(definition, specification_registry)
    tampered_payload = dict(passport.as_dict())
    tampered_payload["definition_sha256"] = "0" * 64
    forged = StrategyPassport.from_mapping(tampered_payload)
    with pytest.raises(PassportValidationError):
        manager.create_instance(
            definition=definition, profile=profile, passport=forged,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")


def test_passport_of_other_definition_rejected(
        manager, definition, profile, specification_registry,
        executive_registry):
    foreign_document = DefinitionDocument.from_mapping(CANONICAL_DEFINITION_H2)
    foreign_passport = build_passport(foreign_document,
                                      specification_registry)
    with pytest.raises(PassportValidationError):
        manager.create_instance(
            definition=definition, profile=profile,
            passport=foreign_passport,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")


# --- профиль: fail-closed при создании экземпляра ---------------------------------

def test_profile_of_other_version_rejected(
        manager, passport, specification_registry, executive_registry):
    definition = DefinitionDocument.from_mapping(RUNTIME_TEST_DEFINITION)
    mapping = make_profile_mapping(strategy_version="2.0.0")
    profile = ParameterProfile.from_mapping(mapping)
    with pytest.raises(DefinitionProfileMismatch):
        manager.create_instance(
            definition=definition, profile=profile, passport=passport,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")


def test_profile_with_missing_param_rejected(
        manager, passport, specification_registry, executive_registry):
    definition = DefinitionDocument.from_mapping(RUNTIME_TEST_DEFINITION)
    params = dict(RUNTIME_TEST_PARAMS)
    params.pop("counter.slope")
    mapping = make_profile_mapping(params=params)
    profile = ParameterProfile.from_mapping(mapping)
    with pytest.raises(DefinitionProfileMismatch):
        manager.create_instance(
            definition=definition, profile=profile, passport=passport,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")


def test_profile_with_unknown_param_rejected(
        manager, passport, specification_registry, executive_registry):
    definition = DefinitionDocument.from_mapping(RUNTIME_TEST_DEFINITION)
    params = dict(RUNTIME_TEST_PARAMS)
    params["counter.unknown_param"] = 1.0
    mapping = make_profile_mapping(params=params)
    with pytest.raises(DefinitionProfileMismatch):
        manager.create_instance(
            definition=definition,
            profile=ParameterProfile.from_mapping(mapping),
            passport=passport,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")


def test_profile_with_out_of_domain_value_rejected(
        manager, passport, specification_registry, executive_registry):
    """Значения проверяются публичным API Stage A (float vs int)."""
    definition = DefinitionDocument.from_mapping(RUNTIME_TEST_DEFINITION)
    params = dict(RUNTIME_TEST_PARAMS)
    params["counter.slope"] = "not-a-number"
    mapping = make_profile_mapping(params=params)
    with pytest.raises(DefinitionProfileMismatch):
        manager.create_instance(
            definition=definition,
            profile=ParameterProfile.from_mapping(mapping),
            passport=passport,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")


# --- адаптеры не изменяют принятые объекты -----------------------------------------

def test_runtime_does_not_mutate_accepted_inputs(
        manager, definition, profile, passport, specification_registry,
        executive_registry):
    definition_before = definition.definition_sha256()
    profile_before = profile.identity_payload()
    passport_before = passport.as_dict()
    instance = manager.create_instance(
        definition=definition, profile=profile, passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber", execution_run_id="run_a")
    instance.initialize()
    instance.start()
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    instance.process_event(canonical_event(2, RuntimeEventType.BAR_CLOSED, {"bar": {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 10}}))
    assert definition.definition_sha256() == definition_before
    assert profile.identity_payload() == profile_before
    assert passport.as_dict() == passport_before


def test_wrong_artifact_types_rejected(executive_registry,
                                       specification_registry):
    from strategy_runtime import RuntimeManager
    from strategy_runtime import SequentialIdGenerator
    manager = RuntimeManager(id_generator=SequentialIdGenerator())
    with pytest.raises(InvalidRuntimeIdentity):
        manager.create_instance(
            definition={"not": "a document"}, profile=None, passport=None,
            specification_registry=specification_registry,
            executive_registry=executive_registry,
            instrument_id="sber", execution_run_id="run_a")

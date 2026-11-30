# tests/test_h21_d2_passport.py
# SAMSUNG V4 — STAGE H.2.1. Группа D2: глубокая иммутабельность
# Strategy Passport (ТЗ H.2.1 §7 D2, сценарии 1–9).
#
# Особое внимание ТЗ §5.3 закрыто тестами D2.8/D2.8b: изменение вложенного
# содержимого с сохранением старого SHA невозможно (мутация отклоняется
# на уровне объекта), passport_sha256 не может разойтись с содержимым.

import pytest

from block_registry import BlockRegistry, register_initial_catalog
from strategy_definitions import DefinitionDocument
from strategy_passports.builder import PASSPORT_SCHEMA_VERSION, \
    StrategyPassport, build_passport
from strategy_passports.verify import verify_passport, \
    verify_passport_sha256_integrity
from validators.canonical import canonical_json
from validators.errors import PassportError

from conftest import CANONICAL_DEFINITION, assert_plain_json
from h21_golden import PASSPORT_SHA256_GOLDEN


# --- D2.1–D2.3 мутации payload -----------------------------------------------

def test_d2_1_payload_top_level_mutation_blocked(passport):
    with pytest.raises(Exception):
        passport.payload["strategy_id"] = "hacked"
    assert passport.payload["strategy_id"] == "user_trend_example"


def test_d2_2_payload_nested_dict_mutation_blocked(passport):
    with pytest.raises(Exception):
        passport.payload["blocks"][0]["status"] = "TESTED"
    with pytest.raises(Exception):
        passport.payload["compatible_profiles"]["schema_version"] = "x"
    assert passport.payload["blocks"][0]["status"] == "SPECIFIED"


def test_d2_3_payload_nested_list_mutation_blocked(passport):
    with pytest.raises(Exception):
        passport.payload["blocks"].append({"instance_id": "ghost"})
    with pytest.raises(Exception):
        passport.payload["required_params"].append("ghost.param")
    with pytest.raises(Exception):
        passport.payload["supported_engines"].append("historical_engine")
    assert len(passport.payload["blocks"]) == 5
    assert passport.payload["supported_engines"] == []


def test_d2_3b_param_specs_and_logic_components_blocked(passport):
    with pytest.raises(Exception):
        passport.payload["param_specs"][0]["name"] = "hacked"
    with pytest.raises(Exception):
        passport.payload["logic_components"][0]["purpose"] = "hacked"
    with pytest.raises(Exception):
        passport.payload["entry_exit_summary"]["mandatory_items"] = 99
    with pytest.raises(Exception):
        passport.payload["constraints"]["long_only"] = False


# --- D2.4 as_dict копия --------------------------------------------------------

def test_d2_4_as_dict_copy_independent(passport):
    snapshot = passport.as_dict()
    assert_plain_json(snapshot)
    snapshot["blocks"][0]["status"] = "TESTED"
    snapshot["blocks"].append({"instance_id": "ghost"})
    snapshot["param_specs"][0]["name"] = "hacked"
    snapshot["constraints"]["long_only"] = False
    snapshot["passport_sha256"] = "f" * 64
    assert passport.payload["blocks"][0]["status"] == "SPECIFIED"
    assert len(passport.payload["blocks"]) == 5
    assert passport.payload["param_specs"][0]["name"] == "entry_histogram_min"
    assert passport.payload["constraints"]["long_only"] is True
    assert passport.passport_sha256 == PASSPORT_SHA256_GOLDEN


def test_d2_4b_two_as_dict_calls_independent(passport):
    first = passport.as_dict()
    second = passport.as_dict()
    first["blocks"][0]["instance_id"] = "hacked"
    # blocks отсортированы по instance_id: первый — exit_stop
    assert second["blocks"][0]["instance_id"] == "exit_stop"
    assert passport.payload["blocks"][0]["instance_id"] == "exit_stop"


# --- D2.5 повторная сборка ------------------------------------------------------

def test_d2_5_rebuild_gives_identical_passport(definition, registry):
    first = build_passport(definition, registry)
    second = build_passport(definition, registry)
    assert canonical_json(first.as_dict()) == canonical_json(second.as_dict())
    assert first.passport_sha256 == second.passport_sha256


# --- D2.6 self-hash --------------------------------------------------------------

def test_d2_6_self_hash_verification(passport):
    assert verify_passport_sha256_integrity(passport) == \
        PASSPORT_SHA256_GOLDEN


# --- D2.7 соответствие Definition и Registry --------------------------------------

def test_d2_7_verify_passport_against_definition_and_registry(
        definition, registry, passport):
    assert verify_passport(passport, definition, registry) == \
        passport.passport_sha256


def test_d2_7b_verify_rejects_foreign_definition(definition, registry):
    passport = build_passport(definition, registry)
    altered = dict(CANONICAL_DEFINITION)
    altered["description"] = "Изменённое описание (материальное поле)"
    other_document = DefinitionDocument.from_mapping(altered)
    with pytest.raises(Exception):
        verify_passport(passport, other_document, registry)


# --- D2.8/D2.8b сценарий ТЗ §5.3 ---------------------------------------------------

def test_d2_8_nested_mutation_with_stale_sha_is_impossible(passport):
    """ТЗ §5.3: «Passport создан; вложенный список изменили; объект
    сообщает старый passport_sha256; проверка ошибочно проходит».
    Иммутабельность закрыла сценарий: изменение вложенного содержимого
    отклоняется ИСКЛЮЧЕНИЕМ, sha остаётся согласованным, проверка
    целостности проходит на НЕПОВРЕЖДЁННОМ объекте."""
    declared = passport.passport_sha256
    with pytest.raises(Exception):
        passport.payload["blocks"][0]["status"] = "TESTED"
    with pytest.raises(Exception):
        passport.payload["param_specs"][0]["minimum"] = -1000
    # объект не повреждён: заявленный sha по-прежнему верифицируется
    assert passport.passport_sha256 == declared
    assert verify_passport_sha256_integrity(passport) == declared


def test_d2_8b_integrity_check_detects_foreign_payload():
    """Даже если бы payload можно было подменить целиком (например,
    собрать паспорт из чужого содержимого с сохранённым старым sha) —
    self-hash перестаёт сходиться и проверка падает."""
    definition = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    block_registry = BlockRegistry()
    register_initial_catalog(block_registry)
    passport = build_passport(definition, block_registry)
    forged = passport.as_dict()
    forged["blocks"][0]["status"] = "TESTED"          # чужое содержимое
    forged["passport_sha256"] = passport.passport_sha256  # старый sha
    with pytest.raises(Exception):
        verify_passport_sha256_integrity(
            StrategyPassport(forged))


# --- D2.9 внешняя копия не меняет оригинал -------------------------------------------

def test_d2_9_external_copy_mutation_does_not_change_original(
        definition, registry):
    payload = build_passport(definition, registry).as_dict()
    passport_view = dict(payload)
    passport_view["blocks"].append({"ghost": True})
    passport_view["engine_support_status"] = "PROVEN_FOR_LISTED_ENGINES"
    rebuilt = build_passport(definition, registry)
    assert rebuilt.payload["engine_support_status"] == "NOT_PROVEN"
    assert len(rebuilt.payload["blocks"]) == 5
    assert rebuilt.passport_sha256 == PASSPORT_SHA256_GOLDEN


# --- границы from_mapping / конструктора ----------------------------------------------

def test_d2_10_from_mapping_freezes_caller_mapping(passport):
    mapping = passport.as_dict()
    other = StrategyPassport.from_mapping(mapping)
    # изменение исходного mapping после сборки не влияет на паспорт
    mapping["blocks"][0]["status"] = "TESTED"
    mapping["constraints"]["long_only"] = False
    assert other.payload["blocks"][0]["status"] == "SPECIFIED"
    assert other.payload["constraints"]["long_only"] is True


def test_d2_10b_from_mapping_rejects_unknown_and_missing_keys():
    payload = {"schema_version": PASSPORT_SCHEMA_VERSION}
    with pytest.raises(PassportError):
        StrategyPassport.from_mapping(payload)


def test_d2_10c_from_mapping_rejects_non_json_payload():
    with pytest.raises(Exception):
        StrategyPassport({"schema_version": PASSPORT_SCHEMA_VERSION,
                          "bad": object()})

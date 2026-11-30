# tests/test_h21_d1_definition.py
# SAMSUNG V4 — STAGE H.2.1. Группа D1: глубокая иммутабельность
# Strategy Definition (ТЗ H.2.1 §7 D1, сценарии 1–7 + расширения).
#
# Каждый тест доказывает конкретное требование ТЗ §4.2:
#   1. изменение исходного mapping после создания не меняет Definition;
#   2. изменение вложенных объектов через сам Definition невозможно;
#   3. обход через вложенный список/словарь/комбинацию невозможен;
#   4. as_dict() — независимая JSON-совместимая глубокая копия;
#   5. изменение результата as_dict() не влияет на Definition;
#   6. повторная загрузка того же документа — идентичный hash;
#   7. definition_sha256() детерминирован (и равен золотому якорю H.2).

import copy

import pytest

from strategy_definitions import DefinitionDocument
from validators.canonical import canonical_json
from validators.immutability import ImmutabilityError, deep_freeze, \
    jsonable_copy

from conftest import (
    CANONICAL_DEFINITION,
    assert_plain_json,
)
from h21_golden import DEFINITION_SHA256_GOLDEN


# --- D1.1 исходный mapping ---------------------------------------------------

def test_d1_1_source_mapping_mutation_after_load(definition):
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    document = DefinitionDocument.from_mapping(mapping)
    snapshot = document.as_dict()
    # Изменяем ВСЕ переданные контейнеры по месту.
    mapping["blocks"][0]["instance_id"] = "hacked"
    mapping["entry_logic"]["mandatory"][0]["condition_id"] = "hacked"
    mapping["entry_logic"]["veto"].append({"condition_id": "ghost",
                                           "instance_id": "momentum",
                                           "operator": "is_true"})
    mapping["exit_logic"]["rules"][0]["priority"] = 999
    mapping["constraints"]["long_only"] = False
    mapping["parameters"][0]["description"] = "hacked"
    assert document.as_dict() == snapshot
    assert document.blocks[0].instance_id == "trend_filter"


# --- D1.2 вложенный dict через Definition -------------------------------------

def test_d1_2_nested_dict_mutation_blocked(definition):
    with pytest.raises(Exception):
        definition.entry_logic["mandatory"][0]["condition_id"] = "hacked"
    assert definition.entry_logic["mandatory"][0]["condition_id"] == \
        "c_trend_mode"


def test_d1_2b_constraints_and_data_requirements_blocked(definition):
    with pytest.raises(Exception):
        definition.constraints["long_only"] = False
    with pytest.raises(Exception):
        definition.data_requirements["min_history_candles"] = 1
    assert definition.constraints["long_only"] is True
    assert definition.data_requirements["min_history_candles"] == 120


# --- D1.3 вложенный list через Definition -------------------------------------

def test_d1_3_nested_list_mutation_blocked(definition):
    with pytest.raises(Exception):
        definition.entry_logic["mandatory"].append({"condition_id": "ghost"})
    with pytest.raises(Exception):
        definition.blocks[0].instance_id = "hacked"  # frozen dataclass
    assert len(definition.entry_logic["mandatory"]) == 2


# --- D1.4 несколько уровней вложенности ---------------------------------------

def test_d1_4_deep_nesting_mutation_blocked(scoring_definition):
    # уровень 1: entry_logic (mappingproxy)
    # уровень 2: scoring_groups (tuple)
    # уровень 3: scoring_groups[0] (mappingproxy)
    # уровень 4: conditions (tuple)
    # уровень 5: conditions[0] (mappingproxy) -> запись значения
    with pytest.raises(Exception):
        scoring_definition.entry_logic["scoring_groups"][0]["conditions"][0][
            "operator"] = "lt"
    assert scoring_definition.entry_logic["scoring_groups"][0][
        "conditions"][0]["operator"] == "gt"
    with pytest.raises(Exception):
        scoring_definition.entry_logic["scoring_groups"][0][
            "weight_param"] = "hacked"
    with pytest.raises(Exception):
        scoring_definition.entry_logic["scoring_groups"][0][
            "conditions"].append({})
    assert len(scoring_definition.entry_logic["scoring_groups"][0][
        "conditions"]) == 1


def test_d1_4b_exit_logic_nested_blocked(definition):
    with pytest.raises(Exception):
        definition.exit_logic["rules"][0]["priority"] = 999
    with pytest.raises(Exception):
        definition.exit_logic["rules"].append(
            {"rule_id": "r_ghost", "instance_id": "exit_stop",
             "priority": 1})
    assert definition.exit_logic["rules"][0]["priority"] == 10


def test_d1_4c_display_metadata_nested_blocked():
    payload = dict(CANONICAL_DEFINITION)
    payload["display_metadata"] = {
        "entry_histogram_min": {
            "display_name": "Entry Histogram Min",
            "description": "Минимум гистограммы MACD",
            "category": "entry", "simple_visible": True,
            "advanced_visible": True, "display_order": 10,
            "unit": "", "help_text": ""},
    }
    document = DefinitionDocument.from_mapping(payload)
    with pytest.raises(Exception):
        document.display_metadata["entry_histogram_min"][
            "display_name"] = "hacked"
    with pytest.raises(Exception):
        document.display_metadata["entry_histogram_min"].update(
            {"display_order": 999})
    assert document.display_metadata["entry_histogram_min"][
        "display_name"] == "Entry Histogram Min"


def test_d1_4d_parameters_spec_nested_blocked(definition):
    with pytest.raises(Exception):
        definition.parameters[0]["description"] = "hacked"
    with pytest.raises(Exception):
        definition.parameters[0].update({"minimum": -1})
    assert definition.parameters[0]["description"] == \
        "Минимум гистограммы MACD (значение в профиле)"


# --- D1.5/D1.5b as_dict независимость ------------------------------------------

def test_d1_5_as_dict_copy_mutation_does_not_affect_definition(definition):
    snapshot = definition.as_dict()
    snapshot["constraints"]["long_only"] = False
    snapshot["entry_logic"]["mandatory"][0]["condition_id"] = "hacked"
    snapshot["entry_logic"]["mandatory"].append({"ghost": True})
    snapshot["blocks"][0]["instance_id"] = "hacked"
    snapshot["exit_logic"]["rules"][0]["priority"] = 999
    assert definition.constraints["long_only"] is True
    assert definition.entry_logic["mandatory"][0]["condition_id"] == \
        "c_trend_mode"
    assert len(definition.entry_logic["mandatory"]) == 2
    assert definition.blocks[0].instance_id == "trend_filter"
    assert definition.exit_logic["rules"][0]["priority"] == 10


def test_d1_5b_as_dict_plain_json_and_independent_copies(definition):
    first = definition.as_dict()
    second = definition.as_dict()
    # обычные JSON-структуры, без mappingproxy/tuple
    assert_plain_json(first)
    # два вызова не разделяют контейнеры
    first["entry_logic"]["mandatory"].append({"ghost": True})
    first["constraints"]["long_only"] = False
    assert second["constraints"]["long_only"] is True
    assert len(second["entry_logic"]["mandatory"]) == 2
    # третий вызов снова чист
    assert_plain_json(definition.as_dict())


# --- D1.6 повторная загрузка -----------------------------------------------------

def test_d1_6_reload_creates_identical_document(definition):
    payload = definition.as_dict()
    # изменение payload между загрузками не влияет (см. D1.5)
    restored = DefinitionDocument.from_mapping(payload)
    assert canonical_json(restored.as_dict()) == canonical_json(payload)
    assert restored.definition_sha256() == definition.definition_sha256()


# --- D1.7 стабильность hash + золотой якорь --------------------------------------

def test_d1_7_definition_sha256_stable_and_matches_h2_anchor(definition):
    values = {definition.definition_sha256()
              for _ in range(5)}
    assert len(values) == 1
    assert definition.definition_sha256() == DEFINITION_SHA256_GOLDEN


def test_d1_7b_material_payload_excludes_display_metadata():
    payload = dict(CANONICAL_DEFINITION)
    payload["display_metadata"] = {
        "entry_histogram_min": {
            "display_name": "X", "description": "Y", "category": "entry",
            "simple_visible": True, "advanced_visible": True,
            "display_order": 1, "unit": "", "help_text": ""},
    }
    document = DefinitionDocument.from_mapping(payload)
    assert "display_metadata" not in document.material_payload()
    assert document.definition_sha256() == DEFINITION_SHA256_GOLDEN


# --- отказоустойчивость deep_freeze (fail-closed) ---------------------------------

def test_d1_8_deep_freeze_rejects_cycles_and_non_json():
    cyclic = {"a": 1}
    cyclic["self"] = cyclic
    with pytest.raises(ImmutabilityError):
        deep_freeze(cyclic)
    cyclic_list = [1, 2]
    cyclic_list.append(cyclic_list)
    with pytest.raises(ImmutabilityError):
        deep_freeze(cyclic_list)
    with pytest.raises(ImmutabilityError):
        deep_freeze({"bad": {1, 2, 3}})          # set
    with pytest.raises(ImmutabilityError):
        deep_freeze({"bad": b"bytes"})           # bytes
    with pytest.raises(ImmutabilityError):
        deep_freeze({"bad": object()})           # произвольный объект
    with pytest.raises(ImmutabilityError):
        deep_freeze({"bad": float("nan")})       # NaN
    with pytest.raises(ImmutabilityError):
        deep_freeze({1: "non-string key"})       # не-строковый ключ


def test_d1_8b_constructor_rejects_non_json_nested_structure(registry):
    from strategy_definitions.model import BlockInstance, BlockRole
    with pytest.raises(ImmutabilityError):
        DefinitionDocument(
            schema_version="strategy_definition_v1",
            strategy_id="user_trend_example",
            strategy_version="1.0.0",
            family="trend_following",
            name="n", description="d",
            blocks=(BlockInstance(instance_id="trend_filter",
                                  block_id="adx_regime",
                                  block_version="1.0.0",
                                  role=BlockRole.ENTRY_FILTER),),
            entry_logic={"bad": object()},
        )


def test_d1_8c_from_mapping_rejects_cyclic_document():
    cyclic = dict(CANONICAL_DEFINITION)
    cyclic["entry_logic"] = {"mandatory": []}
    cyclic["entry_logic"]["self"] = cyclic["entry_logic"]
    # validate_json_value H.2 (неизменённый) останавливает цикл раньше
    # (RecursionError); deep_freeze H.2.1 — ImmutabilityError. Оба
    # исхода fail-closed: цикл в документ невозможен.
    with pytest.raises((ImmutabilityError, RecursionError)):
        DefinitionDocument.from_mapping(cyclic)


def test_d1_9_deep_freeze_jsonable_roundtrip():
    source = {"a": [1, 2.5, "x", True, None],
              "b": {"c": {"d": [1, [2]]}}}
    frozen = deep_freeze(source)
    # исходник можно менять после заморозки — без влияния
    source["b"]["c"]["d"].append("later")
    source["a"].append("later")
    restored = jsonable_copy(frozen)
    assert restored == {"a": [1, 2.5, "x", True, None],
                        "b": {"c": {"d": [1, [2]]}}}
    assert canonical_json(jsonable_copy(frozen)) == \
        canonical_json({"a": [1, 2.5, "x", True, None],
                        "b": {"c": {"d": [1, [2]]}}})


def test_d1_10_document_and_block_instances_isolated(registry):
    document_a = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    document_b = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    assert document_a.definition_sha256() == \
        document_b.definition_sha256()
    assert document_a.blocks is not document_b.blocks
    assert document_a.entry_logic is not document_b.entry_logic
    assert document_a.parameters[0] is not document_b.parameters[0]

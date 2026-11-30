# tests/test_a_definitions.py
# SAMSUNG V4 — STAGE H.2. Группа A: Definition tests (ТЗ §12.A).
#   корректная загрузка; корректная сериализация; дубликаты block
#   instance ID; отсутствующий block; неизвестный block; несовместимая
#   версия; неверная структура Entry/Exit; неизвестные поля;
#   некорректные ссылки.

import copy

import pytest

from strategy_definitions import (
    DefinitionDocument,
    MAX_BLOCKS,
)
from strategy_definitions.validate import (
    collect_param_universe,
    validate_references,
)
from validators.errors import DefinitionError
from conftest import CANONICAL_DEFINITION


def test_valid_definition_loads(definition, registry):
    assert definition.strategy_id == "user_trend_example"
    assert definition.strategy_version == "1.0.0"
    assert len(definition.blocks) == 5
    assert definition.entry_logic["mandatory"][0]["condition_id"] == \
        "c_trend_mode"


def test_definition_serialization_roundtrip(definition):
    """as_dict -> from_mapping -> равный material payload и hash."""
    restored = DefinitionDocument.from_mapping(definition.as_dict())
    assert restored.as_dict() == definition.as_dict()
    assert restored.definition_sha256() == definition.definition_sha256()


def test_duplicate_block_instance_id_rejected():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["blocks"].append(dict(mapping["blocks"][0]))
    with pytest.raises(DefinitionError, match="дубликат instance_id"):
        DefinitionDocument.from_mapping(mapping)


def test_unknown_block_reference_fails_closed(registry):
    """Ссылка на незарегистрированный блок -> отказ (ТЗ §4)."""
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["blocks"][0]["block_id"] = "nonexistent_block"
    document = DefinitionDocument.from_mapping(mapping)
    with pytest.raises(DefinitionError, match="неизвестный блок"):
        validate_references(document, registry)


def test_unknown_block_version_fails_closed(registry):
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["blocks"][0]["block_version"] = "9.9.9"
    document = DefinitionDocument.from_mapping(mapping)
    with pytest.raises(DefinitionError, match="неизвестный блок или версия"):
        validate_references(document, registry)


def test_incompatible_schema_version_rejected():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["schema_version"] = "strategy_definition_v2"
    with pytest.raises(DefinitionError, match="schema_version"):
        DefinitionDocument.from_mapping(mapping)


def test_missing_required_field_rejected():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    del mapping["blocks"]
    with pytest.raises(DefinitionError, match="обязательное поле"):
        DefinitionDocument.from_mapping(mapping)


def test_unknown_field_rejected_silently_ignored_never():
    """Неизвестные поля НЕ игнорируются молча (ТЗ §4)."""
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["sneaky_field"] = {"trade": "everything"}
    with pytest.raises(DefinitionError, match="неизвестные ключи"):
        DefinitionDocument.from_mapping(mapping)


def test_unknown_field_inside_block_rejected():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["blocks"][0]["weight"] = 42
    with pytest.raises(DefinitionError, match="неизвестные ключи"):
        DefinitionDocument.from_mapping(mapping)


def test_unknown_operator_rejected():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["entry_logic"]["mandatory"][0]["operator"] = "makes_money"
    with pytest.raises(DefinitionError, match="неизвестный оператор"):
        DefinitionDocument.from_mapping(mapping)


def test_condition_referencing_unknown_instance_rejected():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["entry_logic"]["mandatory"][0]["instance_id"] = "ghost_instance"
    with pytest.raises(DefinitionError, match="неизвестный экземпляр"):
        DefinitionDocument.from_mapping(mapping)


def test_condition_referencing_exit_instance_rejected():
    """Условия входа не могут ссылаться на exit_rule-экземпляр."""
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["entry_logic"]["mandatory"][0]["instance_id"] = "exit_stop"
    with pytest.raises(DefinitionError, match="недопустимую для условий"):
        DefinitionDocument.from_mapping(mapping)


def test_operand_param_without_declaration_rejected(registry):
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["entry_logic"]["mandatory"][1]["operand_param"] = \
        "never_declared"
    document = DefinitionDocument.from_mapping(mapping)
    with pytest.raises(DefinitionError, match="не объявлен"):
        validate_references(document, registry)


def test_operand_param_of_foreign_instance_rejected(registry):
    """operand_param обязан ссылаться на параметр ТОГО ЖЕ экземпляра."""
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["entry_logic"]["mandatory"][1]["operand_param"] = \
        "trend_filter.trend_threshold"  # subject = momentum
    document = DefinitionDocument.from_mapping(mapping)
    with pytest.raises(DefinitionError, match="чужой экземпляр"):
        validate_references(document, registry)


def test_literal_value_in_condition_rejected():
    """Литеральные значения в definition запрещены: только operand_param."""
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["entry_logic"]["mandatory"][1] = {
        "condition_id": "c_bad", "instance_id": "momentum",
        "operator": "gt", "threshold": 0.5,
    }
    with pytest.raises(DefinitionError, match="неизвестные ключи"):
        DefinitionDocument.from_mapping(mapping)


def test_exit_rule_referencing_non_exit_instance_rejected():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["exit_logic"]["rules"][0]["instance_id"] = "momentum"
    with pytest.raises(DefinitionError, match="exit_rule"):
        DefinitionDocument.from_mapping(mapping)


def test_exit_rule_family_mismatch_rejected(registry):
    """Роль exit_rule требует семейства position_management_exit."""
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["blocks"][3] = {
        "instance_id": "exit_stop", "block_id": "ema",
        "block_version": "1.0.0", "role": "exit_rule",
    }
    document = DefinitionDocument.from_mapping(mapping)
    with pytest.raises(DefinitionError, match="position_management_exit"):
        validate_references(document, registry)


def test_veto_allowed_without_mandatory():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    del mapping["entry_logic"]["mandatory"]
    document = DefinitionDocument.from_mapping(mapping)
    assert document.entry_logic["veto"][0]["condition_id"] == \
        "c_momentum_down"


def test_empty_entry_logic_object_rejected():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["entry_logic"] = {}
    with pytest.raises(DefinitionError, match="пустой объект"):
        DefinitionDocument.from_mapping(mapping)


def test_group_depth_limit_enforced():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    nested = {"condition_id": "c1", "instance_id": "trend_filter",
              "operator": "is_true"}
    # строим цепочку глубиной 6 (> MAX_LOGIC_DEPTH=4)
    node = {"group_id": "grp1", "type": "and",
            "children": [nested,
                         {"condition_id": "c2",
                          "instance_id": "trend_filter",
                          "operator": "is_true"}]}
    for level in range(2, 7):
        node = {"group_id": f"grp{level}", "type": "or", "children": [
            node,
            {"condition_id": f"cx{level}x",
             "instance_id": "trend_filter", "operator": "is_true"},
        ]}
    mapping["entry_logic"] = {"mandatory": [node]}
    with pytest.raises(DefinitionError, match="глубина"):
        DefinitionDocument.from_mapping(mapping)


def test_group_width_limit_enforced():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["entry_logic"] = {"mandatory": [{
        "group_id": "wide", "type": "and",
        "children": [{"condition_id": f"c{i}",
                      "instance_id": "trend_filter",
                      "operator": "is_true"} for i in range(17)],
    }]}
    with pytest.raises(DefinitionError, match="ширина группы"):
        DefinitionDocument.from_mapping(mapping)


def test_too_many_blocks_rejected():
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    extra = {"instance_id": "extra_ema", "block_id": "ema",
             "block_version": "1.0.0", "role": "entry_filter"}
    mapping["blocks"] = [dict(extra, instance_id=f"extra_{i}")
                         for i in range(MAX_BLOCKS + 1)]
    with pytest.raises(DefinitionError, match="получено 65"):
        DefinitionDocument.from_mapping(mapping)


def test_weight_param_rules(registry):
    """weight_param: только definition-level float с minimum>=0."""
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["entry_logic"]["scoring_groups"] = [{
        "group_id": "g_score",
        "conditions": [{"condition_id": "c_s1",
                        "instance_id": "trend_filter",
                        "operator": "is_true"}],
        "weight_param": "trend_filter.trend_threshold",
    }]
    document = DefinitionDocument.from_mapping(mapping)
    with pytest.raises(DefinitionError, match="УРОВНЯ definition"):
        validate_references(document, registry)

    mapping["entry_logic"]["scoring_groups"][0]["weight_param"] = \
        "entry_histogram_min"
    # entry_histogram_min: float, minimum=0.0 — валидно
    document = DefinitionDocument.from_mapping(mapping)
    universe = validate_references(document, registry)
    assert "entry_histogram_min" in universe


def test_param_universe_names_and_uniqueness(registry, definition):
    universe = collect_param_universe(definition, registry)
    assert "trend_filter.adx_period" in universe
    assert "entry_histogram_min" in universe
    assert all(spec.get("required", True) is not None
               for spec in universe.values())


def test_display_metadata_change_keeps_definition_hash():
    """Граница материальности: display_metadata не входит в hash."""
    mapping_with_display = copy.deepcopy(CANONICAL_DEFINITION)
    mapping_with_display["display_metadata"] = {
        "entry_histogram_min": {
            "display_name": "Порог",
            "description": "Описание",
            "category": "entry",
            "simple_visible": True,
            "advanced_visible": True,
            "display_order": 1,
            "unit": "",
            "help_text": "",
        },
    }
    doc_with = DefinitionDocument.from_mapping(mapping_with_display)
    doc_without = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    assert doc_with.definition_sha256() == doc_without.definition_sha256()


def test_material_change_breaks_definition_hash():
    """Любое материальное изменение меняет definition_sha256."""
    base = DefinitionDocument.from_mapping(CANONICAL_DEFINITION) \
        .definition_sha256()
    variants = []
    # 1. другая логика (veto убран)
    v1 = copy.deepcopy(CANONICAL_DEFINITION)
    del v1["entry_logic"]["veto"]
    variants.append(v1)
    # 2. другая версия блока
    v2 = copy.deepcopy(CANONICAL_DEFINITION)
    v2["blocks"][1]["block_version"] = "1.0.1"
    variants.append(v2)
    # 3. другое объявление параметра
    v3 = copy.deepcopy(CANONICAL_DEFINITION)
    v3["parameters"][0]["minimum"] = 1.0
    variants.append(v3)
    # 4. другое имя стратегии
    v4 = copy.deepcopy(CANONICAL_DEFINITION)
    v4["name"] = "Other Name"
    variants.append(v4)
    # 5. другие constraints
    v5 = copy.deepcopy(CANONICAL_DEFINITION)
    v5["constraints"] = {"long_only": True, "requires_calendar": True}
    variants.append(v5)
    for variant in variants:
        other = DefinitionDocument.from_mapping(variant).definition_sha256()
        assert other != base, variant["strategy_id"]

# tests/test_h211_blocks_immutability.py
# SAMSUNG V4 — STAGE H.2.1.1. Иммутабельность blocks DefinitionDocument
# при ПРЯМОМ создании объекта (ТЗ H.2.1.1 §3).
#
# Шесть обязательных сценариев ТЗ §3 и их распределение по группам:
#   S1 (§3.1) blocks-список в прямом конструкторе не оставляет
#             изменяемый список внутри объекта  -> группа A;
#   S2 (§3.2) append/extend/присваивание индекса отклоняются
#             с проверкой состояния до/после     -> группа B;
#   S3 (§3.3) внешняя мутация исходного списка не меняет документ
#                                                     -> группа C;
#   S4 (§3.4) некорректный BlockInstance с изменяемым значением поля
#             отклоняется                        -> группа D;
#   S5 (§3.5) from_mapping сохраняет прежнюю сериализацию и SHA
#                                                     -> группа E;
#   S6 (§3.6) повторная загрузка через as_dict() сохраняет исходную
#             идентичность                       -> группа F.
#
# Точные типы отклонения (проверено на Python 3.12.16/3.11.6):
#   tuple.append/extend/pop/insert/clear/remove/sort/reverse ->
#       AttributeError (метод отсутствует у tuple);
#   присваивание по индексу/срезу синтаксисом -> TypeError
#       ('tuple' object does not support item assignment);
#   присваивание поля frozen-dataclass -> dataclasses.FrozenInstanceError.
#
# Правила ТЗ §3 соблюдены: каждая проверка мутации фиксирует КОНКРЕТНЫЙ
# тип исключения (не «любое исключение») и КОНКРЕТНОЕ состояние до и
# после попытки (full_state/canonical_blocks — стабильный JSON-вид
# сериализованного документа); assert True не используется.

import dataclasses
import json

import pytest

from strategy_definitions import DefinitionDocument
from strategy_definitions.model import BlockInstance, BlockRole
from validators.canonical import canonical_json
from validators.errors import DefinitionError
from validators.immutability import deep_freeze, jsonable_copy

from conftest import (
    CANONICAL_DEFINITION,
    canonical_blocks,
    full_state,
    make_direct_definition_blocks,
)
from h211_golden import DEFINITION_SHA256_GOLDEN


def json_dumps(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def json_of_blocks(source):
    return json_dumps([block.as_dict() for block in source])


def _syntax_index_assign(seq, index, value):
    seq[index] = value  # noqa — ожидаемо TypeError на tuple


def _syntax_slice_assign(seq, value):
    seq[0:1] = value  # noqa — ожидаемо TypeError на tuple


def _iadd_blocks(document, extra):
    document.blocks += extra  # noqa — ожидаемо FrozenInstanceError


def _mutation_state_check(document, mutate, expected_exc, match=None):
    """Общая схема: состояние до -> мутация -> точное исключение ->
    состояние после НЕИЗМЕННО (blocks остаётся tuple той же длины)."""
    before_full = full_state(document)
    before_blocks = canonical_blocks(document)
    before_len = len(document.blocks)
    before_first = document.blocks[0].instance_id
    with pytest.raises(expected_exc, match=match):
        mutate()
    assert full_state(document) == before_full, (
        "состояние документа изменилось после отклонённой мутации")
    assert canonical_blocks(document) == before_blocks
    assert len(document.blocks) == before_len
    assert document.blocks[0].instance_id == before_first
    assert type(document.blocks) is tuple


# ===========================================================================
# Группа A — S1: blocks как обычный список в прямом конструкторе
# ===========================================================================

def test_h211_a1_blocks_list_normalized_to_immutable_tuple(valid_blocks):
    source = list(valid_blocks)
    document = make_direct_definition_blocks(source)
    # Внутри объекта НЕТ изменяемого списка: строго tuple.
    assert type(document.blocks) is tuple, (
        f"blocks внутри документа — {type(document.blocks).__name__}, "
        "ожидался tuple (изменяемый список попал в «неизменяемый» объект)")
    # Наблюдаемое состояние блоков идентично источнику.
    assert canonical_blocks(document) == json_of_blocks(source)
    # Содержимое не потеряно и не переупорядочено (порядок = порядок
    # источника, ТЗ §2 п.7).
    assert [b.instance_id for b in document.blocks] == \
        ["trend_filter", "momentum", "vol_filter", "exit_stop",
         "risk_budget"]


def test_h211_a1b_blocks_elements_are_new_frozen_instances(valid_blocks):
    source = list(valid_blocks)
    document = make_direct_definition_blocks(source)
    # Элементы пересозданы: внешние объекты не разделяются с документом.
    for external, internal in zip(source, document.blocks):
        assert internal is not external
        assert type(internal) is BlockInstance
        # Поле блока неизменяемо (frozen dataclass) — точный тип ошибки.
        with pytest.raises(dataclasses.FrozenInstanceError):
            internal.instance_id = "hacked"
        assert internal.instance_id == external.instance_id


def test_h211_a2_tuple_input_also_normalized(valid_blocks):
    document = make_direct_definition_blocks(tuple(valid_blocks))
    assert type(document.blocks) is tuple
    assert canonical_blocks(document) == json_of_blocks(valid_blocks)


# ===========================================================================
# Группа B — S2: попытки мутации полученного blocks отклоняются
# (каждая — с точным типом исключения и состоянием до/после)
# ===========================================================================

def test_h211_b1_append_blocked(valid_blocks):
    document = make_direct_definition_blocks(list(valid_blocks))
    ghost = BlockInstance(instance_id="ghost", block_id="macd",
                          block_version="1.0.0",
                          role=BlockRole.ENTRY_CONFIRMATION)
    _mutation_state_check(
        document, lambda: document.blocks.append(ghost),
        AttributeError)


def test_h211_b2_extend_blocked(valid_blocks):
    document = make_direct_definition_blocks(list(valid_blocks))
    ghost = BlockInstance(instance_id="ghost", block_id="macd",
                          block_version="1.0.0",
                          role=BlockRole.ENTRY_CONFIRMATION)
    _mutation_state_check(
        document, lambda: document.blocks.extend([ghost]),
        AttributeError)


def test_h211_b3_index_assignment_blocked(valid_blocks):
    document = make_direct_definition_blocks(list(valid_blocks))
    hacked = BlockInstance(instance_id="hacked", block_id="adx_regime",
                           block_version="1.0.0",
                           role=BlockRole.ENTRY_FILTER)
    _mutation_state_check(
        document,
        lambda: _syntax_index_assign(document.blocks, 0, hacked),
        TypeError)


def test_h211_b3b_explicit_setitem_attr_blocked(valid_blocks):
    # Явное обращение к __setitem__ у tuple невозможно самим фактом
    # отсутствия метода — AttributeError (тоже отказ в мутации).
    document = make_direct_definition_blocks(list(valid_blocks))
    _mutation_state_check(
        document,
        lambda: document.blocks.__setitem__(0, "x"),
        AttributeError)


def test_h211_b4_slice_assignment_blocked(valid_blocks):
    document = make_direct_definition_blocks(list(valid_blocks))
    ghost = BlockInstance(instance_id="ghost", block_id="macd",
                          block_version="1.0.0",
                          role=BlockRole.ENTRY_CONFIRMATION)
    _mutation_state_check(
        document,
        lambda: _syntax_slice_assign(document.blocks, (ghost,)),
        TypeError)


def test_h211_b5_list_like_methods_blocked(valid_blocks):
    document = make_direct_definition_blocks(list(valid_blocks))
    for name in ("pop", "insert", "clear", "remove", "sort", "reverse"):
        _mutation_state_check(
            document,
            lambda name=name: getattr(document.blocks, name)(),
            AttributeError)


def test_h211_b6_block_instance_field_assignment_blocked(valid_blocks):
    document = make_direct_definition_blocks(list(valid_blocks))
    _mutation_state_check(
        document,
        lambda: setattr(document.blocks[0], "instance_id", "hacked"),
        dataclasses.FrozenInstanceError)


def test_h211_b7_blocks_attribute_reassignment_blocked(valid_blocks):
    document = make_direct_definition_blocks(list(valid_blocks))
    _mutation_state_check(
        document,
        lambda: setattr(document, "blocks", [BlockInstance(
            instance_id="ghost", block_id="macd", block_version="1.0.0",
            role=BlockRole.ENTRY_CONFIRMATION)]),
        dataclasses.FrozenInstanceError)


def test_h211_b8_in_place_concatenation_blocked(valid_blocks):
    document = make_direct_definition_blocks(list(valid_blocks))
    extra = (BlockInstance(instance_id="ghost", block_id="macd",
                           block_version="1.0.0",
                           role=BlockRole.ENTRY_CONFIRMATION),)
    _mutation_state_check(
        document,
        lambda: _iadd_blocks(document, extra),
        dataclasses.FrozenInstanceError)


# ===========================================================================
# Группа C — S3: внешняя мутация исходного списка не влияет на документ
# ===========================================================================

def test_h211_c1_source_list_external_mutation_no_effect(valid_blocks):
    source = list(valid_blocks)
    document = make_direct_definition_blocks(source)
    before_full = full_state(document)
    before_blocks = canonical_blocks(document)

    ghost = BlockInstance(instance_id="ghost", block_id="macd",
                          block_version="1.0.0",
                          role=BlockRole.ENTRY_CONFIRMATION)
    # 1) append извне
    source.append(ghost)
    assert full_state(document) == before_full
    # 2) замена элемента извне
    source[0] = BlockInstance(instance_id="hacked",
                              block_id="adx_regime",
                              block_version="1.0.0",
                              role=BlockRole.ENTRY_FILTER)
    assert full_state(document) == before_full
    # 3) полная очистка источника
    source.clear()
    assert full_state(document) == before_full
    # 4) извлечение элемента извне
    source.append(ghost)
    source.pop()
    assert full_state(document) == before_full
    # Документ по-прежнему содержит ровно исходные блоки в исходном
    # порядке.
    assert canonical_blocks(document) == before_blocks
    assert [b.instance_id for b in document.blocks] == \
        ["trend_filter", "momentum", "vol_filter", "exit_stop",
         "risk_budget"]


# ===========================================================================
# Группа D — S4: некорректный BlockInstance с изменяемым значением поля
# отклоняется (точный тип DefinitionError + содержимое сообщения)
# ===========================================================================

def _construct_with_blocks(blocks):
    return DefinitionDocument(
        schema_version="strategy_definition_v1",
        strategy_id="user_trend_example",
        strategy_version="1.0.0",
        family="trend_following",
        name="n", description="d",
        blocks=blocks,
    )


def test_h211_d1_mutable_instance_id_rejected():
    bad = BlockInstance(instance_id=["mutable_list"],
                        block_id="adx_regime", block_version="1.0.0",
                        role=BlockRole.ENTRY_FILTER)
    with pytest.raises(DefinitionError,
                       match=r"blocks\[0\]\.instance_id"):
        _construct_with_blocks([bad])


def test_h211_d2_mutable_block_id_rejected():
    bad = BlockInstance(instance_id="trend_filter",
                        block_id={"nested": "dict"}, block_version="1.0.0",
                        role=BlockRole.ENTRY_FILTER)
    with pytest.raises(DefinitionError, match=r"blocks\[0\]\.block_id"):
        _construct_with_blocks([bad])


def test_h211_d3_non_semver_block_version_rejected():
    bad = BlockInstance(instance_id="trend_filter",
                        block_id="adx_regime", block_version=100,
                        role=BlockRole.ENTRY_FILTER)
    with pytest.raises(DefinitionError, match=r"blocks\[0\]\.block_version"):
        _construct_with_blocks([bad])


def test_h211_d4_role_plain_string_rejected():
    # Строка "entry_filter" НЕ является BlockRole — отклоняется
    # (в H.2.1 такой объект создавался бы с полем role: str, и
    # as_dict() потерял бы .value).
    bad = BlockInstance(instance_id="trend_filter",
                        block_id="adx_regime", block_version="1.0.0",
                        role="entry_filter")
    with pytest.raises(DefinitionError, match=r"blocks\[0\]\.role"):
        _construct_with_blocks([bad])


def test_h211_d5_non_block_instance_element_rejected():
    # Посторонний объект (dict вместо BlockInstance) в blocks запрещён.
    impostor = {"instance_id": "trend_filter", "block_id": "adx_regime",
                "block_version": "1.0.0", "role": "entry_filter"}
    with pytest.raises(DefinitionError,
                       match=r"blocks\[0\]: ожидается BlockInstance"):
        _construct_with_blocks([impostor])


def test_h211_d6_duplicate_instance_id_rejected():
    first = BlockInstance(instance_id="trend_filter",
                          block_id="adx_regime", block_version="1.0.0",
                          role=BlockRole.ENTRY_FILTER)
    second = BlockInstance(instance_id="trend_filter",
                           block_id="macd", block_version="1.0.0",
                           role=BlockRole.ENTRY_CONFIRMATION)
    with pytest.raises(DefinitionError, match="дубликат instance_id"):
        _construct_with_blocks([first, second])


def test_h211_d7_empty_blocks_rejected():
    with pytest.raises(DefinitionError,
                       match="ожидается список от 1 до"):
        _construct_with_blocks([])


def test_h211_d8_non_sequence_blocks_rejected():
    # Строка, отображение, None, генератор — всё отклоняется
    # (порядок блоков должен быть детерминирован).
    with pytest.raises(DefinitionError, match="ожидается список или кортеж"):
        _construct_with_blocks("trend_filter")
    with pytest.raises(DefinitionError, match="ожидается список или кортеж"):
        _construct_with_blocks({"instance_id": "trend_filter"})
    with pytest.raises(DefinitionError, match="ожидается список или кортеж"):
        _construct_with_blocks(None)
    with pytest.raises(DefinitionError, match="ожидается список или кортеж"):
        _construct_with_blocks(
            b for b in [BlockInstance(instance_id="trend_filter",
                                      block_id="adx_regime",
                                      block_version="1.0.0",
                                      role=BlockRole.ENTRY_FILTER)])


def test_h211_d9_rejection_leaves_no_document(valid_blocks):
    # Отклонение означает: документа не существует (нет частично
    # валидного объекта). Проверяем конкретное состояние: держатель
    # остался пустым, тип исключения точный.
    holder = {}
    bad = BlockInstance(instance_id=["mutable"], block_id="adx_regime",
                        block_version="1.0.0", role=BlockRole.ENTRY_FILTER)
    try:
        holder["document"] = _construct_with_blocks([bad])
    except DefinitionError:
        pass
    else:  # pragma: no cover — защита от регрессии в самом тесте
        raise AssertionError("DefinitionError не был поднят")
    # Конкретное состояние: частично валидный документ НЕ создан и
    # нигде не сохранён.
    assert holder == {}, "объект документа не должен быть создан"
    # Валидный список при этом продолжает работать штатно (состояние
    # источника не затронуто отклонённой попыткой).
    document_ok = make_direct_definition_blocks(list(valid_blocks))
    assert len(document_ok.blocks) == len(valid_blocks)


# ===========================================================================
# Группа E — S5: from_mapping сохраняет прежнюю сериализацию и SHA;
# прямой конструктор даёт сериализационно идентичный документ
# ===========================================================================

def test_h211_e1_from_mapping_sha_matches_h2_golden_anchor(definition):
    values = {definition.definition_sha256() for _ in range(5)}
    assert len(values) == 1, "definition_sha256 недетерминирован"
    assert definition.definition_sha256() == DEFINITION_SHA256_GOLDEN
    # blocks после штатного пути — неизменяемый tuple.
    assert type(definition.blocks) is tuple


def test_h211_e2_direct_constructor_same_sha_as_from_mapping(
        definition, valid_blocks):
    direct = make_direct_definition_blocks(list(valid_blocks))
    # Полная сериализация обоих путей идентична (в каноническом
    # JSON-виде) — прямой путь создания не порождает другой документ.
    assert full_state(direct) == full_state(definition)
    assert direct.definition_sha256() == definition.definition_sha256()
    assert direct.definition_sha256() == DEFINITION_SHA256_GOLDEN


def test_h211_e3_serialization_stable_plain_json(definition, valid_blocks):
    first = definition.as_dict()
    second = definition.as_dict()
    assert json_dumps(first) == json_dumps(second)
    # Никаких внутренних специальных типов (mappingproxy/tuple) в
    # сериализованном документе — только dict/list/скаляры.
    _assert_plain_json(first)
    # canonical_json стабилен.
    assert canonical_json(first) == canonical_json(second)
    direct = make_direct_definition_blocks(list(valid_blocks))
    _assert_plain_json(direct.as_dict())


def _assert_plain_json(value, path="$"):
    if value is None or isinstance(value, (str, bool, int, float)):
        return
    if isinstance(value, dict):
        for key, item in value.items():
            assert isinstance(key, str), f"{path}: ключ не строка"
            _assert_plain_json(item, f"{path}.{key}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _assert_plain_json(item, f"{path}[{index}]")
        return
    raise AssertionError(
        f"{path}: внутренний специальный тип {type(value).__name__} "
        "попал в сериализованный документ")


def test_h211_e4_blocks_order_and_meaning_preserved(definition):
    # ТЗ §2 п.7: смысл и порядок блоков не меняются.
    source_ids = [raw["instance_id"]
                  for raw in CANONICAL_DEFINITION["blocks"]]
    assert [b.instance_id for b in definition.blocks] == source_ids
    source_pairs = [(raw["block_id"], raw["block_version"], raw["role"])
                    for raw in CANONICAL_DEFINITION["blocks"]]
    actual_pairs = [(b.block_id, b.block_version, b.role.value)
                    for b in definition.blocks]
    assert actual_pairs == source_pairs


def test_h211_e5_deep_freeze_mechanics_unchanged():
    # H.2.1-механика (deep_freeze/jsonable_copy) работает как прежде на
    # исправленном модуле — фиксируем конкретный результат и точный тип
    # отклонения (FrozenList — tuple-подкласс: append отсутствует).
    frozen = deep_freeze({"a": [1, {"b": 2}]})
    with pytest.raises(AttributeError):
        frozen["a"].append(3)
    assert jsonable_copy(frozen) == {"a": [1, {"b": 2}]}


# ===========================================================================
# Группа F — S6: повторная загрузка через as_dict() сохраняет идентичность
# ===========================================================================

def test_h211_f1_reload_from_as_dict_preserves_identity(definition):
    payload = definition.as_dict()
    reloaded = DefinitionDocument.from_mapping(payload)
    assert reloaded.definition_sha256() == definition.definition_sha256()
    assert full_state(reloaded) == full_state(definition)
    # blocks: равны по содержанию, разные по ссылке (независимые копии).
    assert reloaded.blocks == definition.blocks
    assert reloaded.blocks is not definition.blocks
    assert type(reloaded.blocks) is tuple


def test_h211_f2_reload_from_direct_constructor_as_dict(valid_blocks):
    direct = make_direct_definition_blocks(list(valid_blocks))
    payload = direct.as_dict()
    reloaded = DefinitionDocument.from_mapping(payload)
    assert reloaded.definition_sha256() == direct.definition_sha256()
    assert full_state(reloaded) == full_state(direct)
    assert reloaded.blocks == direct.blocks


def test_h211_f3_blocks_list_path_reload_identity(valid_blocks):
    # S1 + S6 вместе: blocks, переданный СПИСКОМ в прямой конструктор,
    # нормализуется без изменения сериализации — повторная загрузка даёт
    # ту же идентичность и золотой SHA.
    direct = make_direct_definition_blocks(list(valid_blocks))
    reloaded = DefinitionDocument.from_mapping(direct.as_dict())
    assert reloaded.definition_sha256() == direct.definition_sha256()
    assert reloaded.definition_sha256() == DEFINITION_SHA256_GOLDEN
    assert reloaded.blocks == direct.blocks

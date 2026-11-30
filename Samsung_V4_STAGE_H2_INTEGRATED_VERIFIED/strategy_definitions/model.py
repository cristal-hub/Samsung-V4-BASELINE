# strategy_definitions/model.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2 (+ ИСПРАВЛЕНИЯ H.2.1, H.2.1.1).
# Машиночитаемое определение пользовательской стратегии (Definition).
#
# ИЗМЕНЕНИЕ H.2.1.1 (DEFINITION BLOCKS IMMUTABILITY, ТЗ H.2.1.1 §2):
#   Аудит H.2.1.1 нашёл последний путь нарушения иммутабельности
#   DefinitionDocument: __post_init__ H.2.1 замораживал parameters,
#   entry_logic, exit_logic, constraints, data_requirements,
#   display_metadata, но поле blocks НЕ нормализовалось. При прямом
#   создании объекта (DefinitionDocument(...), минуя from_mapping) в
#   blocks допускалось передать обычный список — он оставался внутри
#   «неизменяемого» документа изменяемым: append/extend/присваивание
#   индекса проходили молча, внешняя мутация исходного списка меняла
#   состояние документа, некорректный BlockInstance (например с
#   instance_id = list) принимался без проверки. Теперь __post_init__
#   НОРМАЛИЗУЕТ blocks при ЛЮБОМ пути создания: строго в tuple из
#   валидных BlockInstance (та же проверка, что и в from_mapping:
#   snake_case instance_id/block_id, SemVer block_version, строго
#   enum BlockRole, уникальность instance_id, границы 1..MAX_BLOCKS);
#   каждый элемент пересоздаётся НОВЫМ BlockInstance из проверенных
#   скалярных полей — изменяемые и посторонние объекты внутрь не
#   попадают. Смысл, порядок блоков, формат сериализации и
#   definition_sha256 НЕ изменились (золотые якоря H.2 проверены
#   тестами H.2.1.1); штатный путь from_mapping не изменён.
#
# ИЗМЕНЕНИЕ H.2.1 (DEEP IMMUTABILITY, ТЗ H.2.1 §4):
#   Ранее __post_init__ защищал ТОЛЬКО внешний словарь каждого поля
#   (types.MappingProxyType(dict(value))): вложенные dict/list оставались
#   изменяемыми (аудит H.2.1: запись в entry_logic.mandatory[0],
#   append в mandatory, запись в exit_logic.rules[0] проходили). Теперь
#   ВСЕ внутренние структуры рекурсивно заморожены через
#   validators.immutability.deep_freeze (MappingProxyType/tuple на каждом
#   уровне), а as_dict()/material_payload() возвращают независимые
#   ОБЫЧНЫЕ JSON-совместимые копии через jsonable_copy — внутренние
#   представления (mappingproxy/tuple) в сериализованный документ не
#   попадают. Формат сериализации и definition_sha256 НЕ изменились
#   (якорные константы golden-хешей проверены тестами D4).
#
# РАЗДЕЛЕНИЕ СУЩНОСТЕЙ (главный принцип ТЗ H.2 §0):
#   Strategy Definition ≠ Parameter Profile ≠ Strategy Runtime.
#   * Definition описывает СТРУКТУРУ стратегии: блоки, связи, логику,
#     ограничения, требования к данным. ЗНАЧЕНИЙ ПАРАМЕТРОВ ЗДЕСЬ НЕТ
#     (ТЗ §4: «В Definition не должны храниться пользовательские значения
#     параметров») — кроме ЯВНЫХ объявлений доменов (ParamSpec-описаний)
#     параметров уровня definition, которые значений не содержат.
#   * Definition ИММУТАБЕЛЬНО; изменение логики меняет definition_sha256.
#   * Неизвестные поля и неподдерживаемые конструкции отклоняются
#     (fail-closed), никак не «молча игнорируются».
#
# Схема: strategy_definition_v1 (полное описание —
# STRATEGY_DEFINITION_SCHEMA.md; JSON Schema — schemas/).

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Tuple

from validators.canonical import validate_json_value
from validators.errors import DefinitionError
from validators.immutability import deep_freeze, jsonable_copy
from validators.ids import (
    require_id,
    require_semver,
    split_strategy_param_name,
)
from validators.materiality import (
    DISPLAY_METADATA_KEY,
    definition_sha256,
    material_definition_payload,
)
from validators.require import (
    check_unknown_keys,
    require_bool,
    require_int,
    require_mapping,
    require_str,
    require_str_list,
)

DEFINITION_SCHEMA_VERSION = "strategy_definition_v1"

# Ограничения схемы (границы против «монолита из сотни индикаторов»,
# STRATEGY_BLOCK_CATALOG_AND_CONTRACTS.md §4 H.1.1; значения — решения
# схемы H.2, зафиксированы в документации и тестах).
MAX_BLOCKS = 64
MAX_DEFINITION_PARAMETERS = 64
MAX_LOGIC_DEPTH = 4          # максимальная вложенность групп AND/OR
MAX_GROUP_WIDTH = 16         # максимум детей в одной группе
MAX_SCORING_GROUPS = 8
MAX_LOGIC_ITEMS = 32         # максимум элементов в mandatory/veto/rules

DOCUMENT_KEYS = frozenset({
    "schema_version", "strategy_id", "strategy_version", "family",
    "name", "description", "blocks", "parameters", "entry_logic",
    "exit_logic", "constraints", "data_requirements", DISPLAY_METADATA_KEY,
})
BLOCK_KEYS = frozenset({"instance_id", "block_id", "block_version", "role"})
CONSTRAINT_KEYS = frozenset({"long_only", "requires_calendar"})
DATA_REQUIREMENT_KEYS = frozenset({"min_history_candles"})
ENTRY_LOGIC_KEYS = frozenset({"mandatory", "scoring_groups", "veto"})
EXIT_LOGIC_KEYS = frozenset({"rules"})
RULE_KEYS = frozenset({"rule_id", "instance_id", "priority"})
SCORING_GROUP_KEYS = frozenset({"group_id", "conditions", "weight_param"})
GROUP_KEYS = frozenset({"group_id", "type", "children"})
CONDITION_KEYS = frozenset({"condition_id", "instance_id", "operator",
                            "operand_param"})

# Роли экземпляров блоков в определении.
class BlockRole(str, enum.Enum):
    ENTRY_FILTER = "entry_filter"
    ENTRY_CONFIRMATION = "entry_confirmation"
    EXIT_RULE = "exit_rule"
    RISK_DECLARATION = "risk_declaration"


# Закрытый словарь операторов условий (структурная валидация H.2;
# исполнение операторов появится в H.3/H.5 — Strategy Runtime и
# Decision Engine. Добавление оператора = изменение схемы).
class ConditionOperator(str, enum.Enum):
    IS_TRUE = "is_true"
    IS_FALSE = "is_false"
    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GE = "ge"
    LT = "lt"
    LE = "le"
    CROSSES_ABOVE = "crosses_above"
    CROSSES_BELOW = "crosses_below"


_OPERATORS_REQUIRING_OPERAND = frozenset({
    ConditionOperator.EQ, ConditionOperator.NE, ConditionOperator.GT,
    ConditionOperator.GE, ConditionOperator.LT, ConditionOperator.LE,
    ConditionOperator.CROSSES_ABOVE, ConditionOperator.CROSSES_BELOW,
})

_LOGIC_SUBJECT_ROLES = frozenset({
    BlockRole.ENTRY_FILTER, BlockRole.ENTRY_CONFIRMATION,
})


@dataclass(frozen=True)
class BlockInstance:
    """Экземпляр блока в определении (ссылка на запись реестра)."""
    instance_id: str
    block_id: str
    block_version: str
    role: BlockRole

    def as_dict(self) -> dict:
        return {"instance_id": self.instance_id,
                "block_id": self.block_id,
                "block_version": self.block_version,
                "role": self.role.value}


@dataclass(frozen=True)
class DefinitionDocument:
    """Иммутабельное определение стратегии (strategy_definition_v1).

    Создание — ТОЛЬКО через from_mapping (строгая структурная валидация).
    Внутренние dict-поля хранятся в канонической форме; as_dict()
    возвращает глубокую копию — внешние мутации не затрагивают документ.
    """
    schema_version: str
    strategy_id: str
    strategy_version: str
    family: str
    name: str
    description: str
    blocks: Tuple[BlockInstance, ...]
    parameters: Tuple[Mapping[str, Any], ...] = field(default=())
    entry_logic: "Mapping[str, Any] | None" = None
    exit_logic: "Mapping[str, Any] | None" = None
    constraints: "Mapping[str, Any] | None" = None
    data_requirements: "Mapping[str, Any] | None" = None
    display_metadata: "Mapping[str, Any] | None" = None

    # --- сериализация -------------------------------------------------------

    def as_dict(self) -> dict:
        """Полный документ (НЕЗАВИСИМАЯ глубокая копия, JSON-совместимая).

        H.2.1: jsonable_copy гарантирует, что (а) результат состоит ТОЛЬКО
        из обычных dict/list/скаляров (внутренние mappingproxy/tuple не
        попадают в документ); (б) каждый вызов возвращает новые контейнеры
        — изменение результата не влияет на Definition. Канонический JSON
        результата идентичен H.2 (кортеж -> массив JSON, сортировка ключей
        неизменна), поэтому definition_sha256 стабилен.
        """
        document: "dict[str, Any]" = {
            "schema_version": self.schema_version,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "family": self.family,
            "name": self.name,
            "description": self.description,
            "blocks": [block.as_dict() for block in self.blocks],
        }
        if self.parameters:
            document["parameters"] = [
                jsonable_copy(spec) for spec in self.parameters]
        if self.entry_logic is not None:
            document["entry_logic"] = jsonable_copy(self.entry_logic)
        if self.exit_logic is not None:
            document["exit_logic"] = jsonable_copy(self.exit_logic)
        if self.constraints is not None:
            document["constraints"] = jsonable_copy(self.constraints)
        if self.data_requirements is not None:
            document["data_requirements"] = jsonable_copy(
                self.data_requirements)
        if self.display_metadata is not None:
            document[DISPLAY_METADATA_KEY] = jsonable_copy(
                self.display_metadata)
        return document

    def material_payload(self) -> dict:
        """Материальная часть документа (см. validators.materiality)."""
        return material_definition_payload(self.as_dict())

    def definition_sha256(self) -> str:
        """Детерминированный hash МАТЕРИАЛЬНОЙ части definition."""
        return definition_sha256(self.as_dict())

    def block_by_instance(self, instance_id: str) -> Optional[BlockInstance]:
        for block in self.blocks:
            if block.instance_id == instance_id:
                return block
        return None

    def definition_level_param_names(self) -> Tuple[str, ...]:
        return tuple(spec["name"] for spec in self.parameters)

    def definition_level_param_spec(self, name: str) -> Optional[Mapping[str, Any]]:
        for spec in self.parameters:
            if spec["name"] == name:
                return spec
        return None

    def entry_exit_summary(self) -> dict:
        """Структурная сводка логики (для паспорта)."""
        entry = self.entry_logic or {}
        exit_logic = self.exit_logic or {}
        mandatory = entry.get("mandatory", []) or []
        veto = entry.get("veto", []) or []
        scoring = entry.get("scoring_groups", []) or []
        rules = exit_logic.get("rules", []) or []
        return {
            "mandatory_items": len(mandatory),
            "veto_items": len(veto),
            "scoring_groups": len(scoring),
            "exit_rules": len(rules),
        }

    # --- строгая сборка ------------------------------------------------------

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "DefinitionDocument":
        """Строгая сборка из отображения (структурная валидация).

        Fail-closed: неизвестные ключи, отсутствующие обязательные поля,
        неверные типы и структуры — DefinitionError; частично валидный
        документ не существует. Ссылки на блоки РЕЕСТРА здесь не
        проверяются (нет реестра) — см. validate_references().
        """
        require_mapping(mapping, "definition document",
                        error=DefinitionError)
        validate_json_value(mapping, "definition document")
        check_unknown_keys(mapping, DOCUMENT_KEYS, "definition document",
                           error=DefinitionError)
        for required_key in ("schema_version", "strategy_id",
                             "strategy_version", "family", "name",
                             "description", "blocks"):
            if required_key not in mapping:
                raise DefinitionError(
                    f"definition: отсутствует обязательное поле "
                    f"'{required_key}'")

        schema_version = mapping["schema_version"]
        if schema_version != DEFINITION_SCHEMA_VERSION:
            raise DefinitionError(
                "definition: schema_version "
                f"{schema_version!r} не поддерживается; поддерживается "
                f"ровно {DEFINITION_SCHEMA_VERSION!r} (несовместимые "
                "схемы не предполагаются, fail-closed)")
        strategy_id = require_id(mapping["strategy_id"], "strategy_id",
                                 error=DefinitionError)
        strategy_version = require_semver(mapping["strategy_version"],
                                          "strategy_version",
                                          error=DefinitionError)
        family = require_id(mapping["family"], "family",
                            error=DefinitionError)
        name = require_str(mapping["name"], "name", max_len=128,
                           error=DefinitionError)
        description = require_str(mapping["description"], "description",
                                  max_len=512, error=DefinitionError)

        blocks_raw = mapping["blocks"]
        if not isinstance(blocks_raw, list) or not (1 <= len(blocks_raw)
                                                   <= MAX_BLOCKS):
            raise DefinitionError(
                f"blocks: ожидается список от 1 до {MAX_BLOCKS} "
                f"экземпляров; получено "
                f"{len(blocks_raw) if isinstance(blocks_raw, list) else type(blocks_raw).__name__}")
        blocks: "list[BlockInstance]" = []
        seen_instances = set()
        for index, raw in enumerate(blocks_raw):
            require_mapping(raw, f"blocks[{index}]",
                            error=DefinitionError)
            check_unknown_keys(raw, BLOCK_KEYS, f"blocks[{index}]",
                               error=DefinitionError)
            for key in BLOCK_KEYS:
                if key not in raw:
                    raise DefinitionError(
                        f"blocks[{index}]: отсутствует '{key}'")
            instance_id = require_id(raw["instance_id"],
                                     f"blocks[{index}].instance_id",
                                     error=DefinitionError)
            if instance_id in seen_instances:
                raise DefinitionError(
                    f"blocks: дубликат instance_id {instance_id!r} "
                    "(каждый экземпляр блока уникален в definition)")
            seen_instances.add(instance_id)
            try:
                role = BlockRole(raw["role"])
            except ValueError as exc:
                raise DefinitionError(
                    f"blocks[{index}]: неизвестная роль "
                    f"{raw['role']!r}; допустимо: "
                    + ", ".join(r.value for r in BlockRole)) from exc
            blocks.append(BlockInstance(
                instance_id=instance_id,
                block_id=require_id(raw["block_id"],
                                    f"blocks[{index}].block_id",
                                    error=DefinitionError),
                block_version=require_semver(
                    raw["block_version"],
                    f"blocks[{index}].block_version",
                    error=DefinitionError),
                role=role,
            ))

        parameters = _validate_parameters(mapping.get("parameters"))

        entry_logic = None
        if mapping.get("entry_logic") is not None:
            entry_logic = _validate_entry_logic(
                mapping["entry_logic"], blocks)
        exit_logic = None
        if mapping.get("exit_logic") is not None:
            exit_logic = _validate_exit_logic(mapping["exit_logic"], blocks)

        constraints = None
        if mapping.get("constraints") is not None:
            constraints = _validate_constraints(mapping["constraints"])
        data_requirements = None
        if mapping.get("data_requirements") is not None:
            data_requirements = _validate_data_requirements(
                mapping["data_requirements"])
        display_metadata = None
        if mapping.get(DISPLAY_METADATA_KEY) is not None:
            display_metadata = _validate_display_metadata(
                mapping[DISPLAY_METADATA_KEY])

        return cls(
            schema_version=schema_version,
            strategy_id=strategy_id,
            strategy_version=strategy_version,
            family=family,
            name=name,
            description=description,
            blocks=tuple(blocks),
            parameters=tuple(dict(spec) for spec in parameters),
            entry_logic=entry_logic,
            exit_logic=exit_logic,
            constraints=constraints,
            data_requirements=data_requirements,
            display_metadata=display_metadata,
        )

    def __post_init__(self) -> None:
        # БЛОКИ (исправление H.2.1.1, ТЗ H.2.1.1 §2): нормализация blocks
        # при ЛЮБОМ пути создания — строго неизменяемый tuple из
        # валидных BlockInstance. В H.2.1 поле blocks не нормализовалось:
        # прямой конструктор оставлял внутри «неизменяемого» документа
        # изменяемый список (append/индекс-присваивание проходили молча,
        # внешние мутации исходного списка меняли документ). Проверка
        # та же, что в from_mapping, поэтому смысл, порядок блоков,
        # сериализация и definition_sha256 не меняются.
        object.__setattr__(self, "blocks", _normalize_blocks(self.blocks))
        # Глубокая (рекурсивная) неизменяемость ВСЕХ внутренних структур
        # (исправление H.2.1, ТЗ §4): dict -> mappingproxy, list -> tuple
        # на КАЖДОМ уровне вложенности. Раньше защищался только внешний
        # словарь поля — вложенные структуры оставались изменяемыми.
        # deep_freeze пересоздаёт контейнеры: внешние ссылки, переданные
        # в from_mapping/конструктор, не разделяются с документом; любые
        # не-JSON значения и циклы отклоняются (fail-closed).
        object.__setattr__(
            self, "parameters",
            tuple(deep_freeze(dict(spec)) for spec in self.parameters))
        for field_name in ("entry_logic", "exit_logic", "constraints",
                           "data_requirements", "display_metadata"):
            value = getattr(self, field_name)
            if value is not None:
                object.__setattr__(self, field_name, deep_freeze(value))


def _normalize_blocks(raw_blocks: Any) -> "Tuple[BlockInstance, ...]":
    """Нормализация blocks в неизменяемый tuple валидных BlockInstance
    (исправление H.2.1.1, ТЗ H.2.1.1 §2).

    Выполняется в __post_init__ при ЛЮБОМ пути создания объекта
    (прямой конструктор И from_mapping), поэтому:
      * blocks, переданный списком/кортежем, превращается в СТРОГО
        неизменяемый tuple — append/extend/присваивание индекса
        отклоняются; исходная последовательность не разделяется с
        документом (её внешние мутации не влияют на документ);
      * каждый элемент обязан быть BlockInstance с допустимыми
        НЕИЗМЕНЯЕМЫМИ значениями полей: instance_id/block_id —
        snake_case-идентификаторы (та же проверка require_id, что в
        from_mapping), block_version — строгая SemVer (require_semver),
        role — строго enum BlockRole (строка «entry_filter» отклоняется);
      * элемент ПЕРЕСОЗДАЁТСЯ новым BlockInstance из проверенных
        скалярных полей: изменяемые значения полей (list/dict/...)
        отклоняются fail-closed, посторонние подтипы с изменяемым
        состоянием внутрь документа не попадают;
      * уникальность instance_id и границы 1..MAX_BLOCKS — как в
        from_mapping.

    Смысл и порядок блоков НЕ меняются; для уже валидного tuple
    from_mapping операция идемпотентна и сериализационно нейтральна
    (as_dict() собирается из значений полей — идентичных исходным).
    Fail-closed: любая недопустимая структура отклоняется
    DefinitionError ДО создания объекта; частично валидный документ
    не существует.
    """
    if not isinstance(raw_blocks, (list, tuple)):
        raise DefinitionError(
            f"blocks: ожидается список или кортеж экземпляров "
            f"BlockInstance; получено {type(raw_blocks).__name__} "
            "(прочие последовательности и итераторы запрещены — "
            "порядок блоков должен быть детерминирован)")
    if not (1 <= len(raw_blocks) <= MAX_BLOCKS):
        raise DefinitionError(
            f"blocks: ожидается список от 1 до {MAX_BLOCKS} "
            f"экземпляров; получено {len(raw_blocks)}")
    seen_instances: "set[str]" = set()
    normalized: "list[BlockInstance]" = []
    for index, block in enumerate(raw_blocks):
        if not isinstance(block, BlockInstance):
            raise DefinitionError(
                f"blocks[{index}]: ожидается BlockInstance; получено "
                f"{type(block).__name__} (посторонние объекты в blocks "
                "запрещены — fail-closed)")
        # Та же проверка полей, что в from_mapping: изменяемое значение
        # (list/dict/...) не является str и отклоняется require_id/
        # require_semver; role обязан быть СТРОГО enum BlockRole —
        # обычная строка "entry_filter" НЕ является экземпляром BlockRole
        # и отклоняется (иначе as_dict() потерял бы .value).
        instance_id = require_id(block.instance_id,
                                 f"blocks[{index}].instance_id",
                                 error=DefinitionError)
        if instance_id in seen_instances:
            raise DefinitionError(
                f"blocks: дубликат instance_id {instance_id!r} "
                "(каждый экземпляр блока уникален в definition)")
        seen_instances.add(instance_id)
        normalized.append(BlockInstance(
            instance_id=instance_id,
            block_id=require_id(block.block_id,
                                f"blocks[{index}].block_id",
                                error=DefinitionError),
            block_version=require_semver(
                block.block_version,
                f"blocks[{index}].block_version",
                error=DefinitionError),
            role=block.role if isinstance(block.role, BlockRole)
            else _reject_role(block.role, index),
        ))
    return tuple(normalized)


def _reject_role(role: Any, index: int) -> "BlockRole":
    """Отклонение значения role, не являющегося enum BlockRole."""
    raise DefinitionError(
        f"blocks[{index}].role: ожидается BlockRole; получено "
        f"{type(role).__name__} {role!r} (строковое значение "
        "недопустимо — используйте BlockRole.ENTRY_FILTER/"
        "ENTRY_CONFIRMATION/EXIT_RULE/RISK_DECLARATION)")


# --- внутренние структурные валидаторы --------------------------------------

def _validate_parameters(raw: Any) -> "list[dict]":
    """Объявления параметров уровня definition (ParamSpec-dict, значений
    параметров ЗДЕСЬ НЕТ — только домены, см. compat моста Stage A)."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise DefinitionError(
            f"parameters: ожидается список объявлений; получено "
            f"{type(raw).__name__}")
    if len(raw) > MAX_DEFINITION_PARAMETERS:
        raise DefinitionError(
            f"parameters: максимум {MAX_DEFINITION_PARAMETERS} объявлений")
    from validators.ids import require_block_param_name
    seen = set()
    result: "list[dict]" = []
    for index, spec in enumerate(raw):
        require_mapping(spec, f"parameters[{index}]",
                        error=DefinitionError)
        from compat import stage_a_bridge as bridge
        try:
            # Полная проверка полей ParamSpec делегируется мосту Stage A:
            # вторая система описания параметров не создаётся (ТЗ §5).
            normalized = dict(spec)
            param_name = require_block_param_name(
                spec.get("name"), f"parameters[{index}].name",
                error=DefinitionError)
            if param_name in seen:
                raise DefinitionError(
                    f"parameters: дубликат имени {param_name!r}")
            seen.add(param_name)
            bridge.param_spec_from_dict(normalized)
        except Exception as exc:
            if isinstance(exc, DefinitionError):
                raise
            raise DefinitionError(
                f"parameters[{index}]: объявление отклонено мостом "
                f"Stage A: {exc}") from exc
        result.append(dict(spec))
    return result


def _validate_condition(raw: Any, where: str,
                        blocks: Tuple[BlockInstance, ...]
                        ) -> dict:
    require_mapping(raw, where, error=DefinitionError)
    check_unknown_keys(raw, CONDITION_KEYS, where, error=DefinitionError)
    for key in ("condition_id", "instance_id", "operator"):
        if key not in raw:
            raise DefinitionError(f"{where}: отсутствует '{key}'")
    condition_id = require_id(raw["condition_id"], f"{where}.condition_id",
                              error=DefinitionError)
    instance_id = require_id(raw["instance_id"], f"{where}.instance_id",
                             error=DefinitionError)
    subject = None
    for block in blocks:
        if block.instance_id == instance_id:
            subject = block
            break
    if subject is None:
        raise DefinitionError(
            f"{where} ({condition_id}): ссылка на неизвестный экземпляр "
            f"блока {instance_id!r} (некорректные ссылки запрещены)")
    if subject.role not in _LOGIC_SUBJECT_ROLES:
        raise DefinitionError(
            f"{where} ({condition_id}): экземпляр {instance_id!r} имеет "
            f"роль {subject.role.value}, недопустимую для условий входа; "
            "условия входа ссылаются только на entry_filter и "
            "entry_confirmation")
    try:
        operator = ConditionOperator(raw["operator"])
    except ValueError as exc:
        raise DefinitionError(
            f"{where} ({condition_id}): неизвестный оператор "
            f"{raw['operator']!r}; допустимый закрытый словарь: "
            + ", ".join(op.value for op in ConditionOperator)) from exc
    operand_param = raw.get("operand_param")
    if operator in _OPERATORS_REQUIRING_OPERAND:
        if operand_param is None:
            raise DefinitionError(
                f"{where} ({condition_id}): оператор {operator.value} "
                "требует operand_param (имя объявленного параметра); "
                "литеральные значения в definition запрещены — значения "
                "параметров хранятся ТОЛЬКО в профилях")
    else:
        if operand_param is not None:
            raise DefinitionError(
                f"{where} ({condition_id}): оператор {operator.value} "
                "не принимает operand_param")
    if operand_param is not None:
        from validators.ids import require_strategy_param_name
        require_strategy_param_name(
            operand_param, f"{where} ({condition_id}).operand_param",
            error=DefinitionError)
    return {"condition_id": condition_id,
            "instance_id": instance_id,
            "operator": operator.value,
            **({"operand_param": operand_param}
               if operand_param is not None else {})}


def _validate_logic_node(raw: Any, where: str,
                         blocks: Tuple[BlockInstance, ...],
                         depth: int) -> dict:
    """Условие ИЛИ группа AND/OR (дерево с ограничением глубины/ширины)."""
    if depth > MAX_LOGIC_DEPTH:
        raise DefinitionError(
            f"{where}: глубина вложенности групп превышает "
            f"{MAX_LOGIC_DEPTH} (ограничение схемы против вырожденных "
            "конструкций)")
    require_mapping(raw, where, error=DefinitionError)
    if "children" in raw:
        check_unknown_keys(raw, GROUP_KEYS, where, error=DefinitionError)
        for key in ("group_id", "type", "children"):
            if key not in raw:
                raise DefinitionError(f"{where}: отсутствует '{key}'")
        group_id = require_id(raw["group_id"], f"{where}.group_id",
                              error=DefinitionError)
        group_type = raw["type"]
        if group_type not in ("and", "or"):
            raise DefinitionError(
                f"{where} ({group_id}): тип группы должен быть 'and' "
                f"или 'or'; получено {group_type!r}")
        children = raw["children"]
        if not isinstance(children, list) or len(children) < 2:
            raise DefinitionError(
                f"{where} ({group_id}): группа требует >= 2 детей")
        if len(children) > MAX_GROUP_WIDTH:
            raise DefinitionError(
                f"{where} ({group_id}): ширина группы {len(children)} "
                f"превышает максимум {MAX_GROUP_WIDTH}")
        validated_children = []
        for index, child in enumerate(children):
            validated_children.append(_validate_logic_node(
                child, f"{where}.children[{index}]", blocks, depth + 1))
        return {"group_id": group_id, "type": group_type,
                "children": validated_children}
    return _validate_condition(raw, where, blocks)


def _validate_entry_logic(raw: Any, blocks: Tuple[BlockInstance, ...]) -> dict:
    require_mapping(raw, "entry_logic", error=DefinitionError)
    check_unknown_keys(raw, ENTRY_LOGIC_KEYS, "entry_logic",
                       error=DefinitionError)
    result: "dict[str, Any]" = {}
    if "mandatory" in raw:
        mandatory = raw["mandatory"]
        if not isinstance(mandatory, list) or \
                not (1 <= len(mandatory) <= MAX_LOGIC_ITEMS):
            raise DefinitionError(
                f"entry_logic.mandatory: ожидается список от 1 до "
                f"{MAX_LOGIC_ITEMS} элементов")
        result["mandatory"] = [
            _validate_logic_node(item, f"entry_logic.mandatory[{i}]",
                                 blocks, 1)
            for i, item in enumerate(mandatory)]
    if "veto" in raw:
        veto = raw["veto"]
        if not isinstance(veto, list) or \
                not (1 <= len(veto) <= MAX_LOGIC_ITEMS):
            raise DefinitionError(
                f"entry_logic.veto: ожидается список от 1 до "
                f"{MAX_LOGIC_ITEMS} элементов")
        result["veto"] = [
            _validate_logic_node(item, f"entry_logic.veto[{i}]",
                                 blocks, 1)
            for i, item in enumerate(veto)]
    if "scoring_groups" in raw:
        scoring = raw["scoring_groups"]
        if not isinstance(scoring, list) or \
                not (1 <= len(scoring) <= MAX_SCORING_GROUPS):
            raise DefinitionError(
                f"entry_logic.scoring_groups: ожидается список от 1 до "
                f"{MAX_SCORING_GROUPS} групп")
        validated_groups = []
        seen_group_ids = set()
        for index, group in enumerate(scoring):
            where = f"entry_logic.scoring_groups[{index}]"
            require_mapping(group, where, error=DefinitionError)
            check_unknown_keys(group, SCORING_GROUP_KEYS, where,
                               error=DefinitionError)
            for key in ("group_id", "conditions", "weight_param"):
                if key not in group:
                    raise DefinitionError(f"{where}: отсутствует '{key}'")
            group_id = require_id(group["group_id"], f"{where}.group_id",
                                  error=DefinitionError)
            if group_id in seen_group_ids:
                raise DefinitionError(
                    f"entry_logic.scoring_groups: дубликат group_id "
                    f"{group_id!r}")
            seen_group_ids.add(group_id)
            conditions = group["conditions"]
            if not isinstance(conditions, list) or \
                    not (1 <= len(conditions) <= MAX_GROUP_WIDTH):
                raise DefinitionError(
                    f"{where} ({group_id}): conditions — плоский список "
                    f"от 1 до {MAX_GROUP_WIDTH} условий")
            validated_conditions = []
            for c_index, condition in enumerate(conditions):
                if isinstance(condition, dict) and \
                        "children" in condition:
                    raise DefinitionError(
                        f"{where} ({group_id}): вложенные группы в "
                        "scoring_groups запрещены (плоский список "
                        "условий)")
                validated_conditions.append(_validate_condition(
                    condition, f"{where}.conditions[{c_index}]", blocks))
            from validators.ids import require_strategy_param_name
            weight_param = require_strategy_param_name(
                group["weight_param"], f"{where} ({group_id}).weight_param",
                error=DefinitionError)
            validated_groups.append({
                "group_id": group_id,
                "conditions": validated_conditions,
                "weight_param": weight_param,
            })
        result["scoring_groups"] = validated_groups
    if not result:
        raise DefinitionError(
            "entry_logic: пустой объект недопустим — задайте mandatory, "
            "veto или scoring_groups (пустая запись не игнорируется "
            "молча)")
    return result


def _validate_exit_logic(raw: Any, blocks: Tuple[BlockInstance, ...]) -> dict:
    require_mapping(raw, "exit_logic", error=DefinitionError)
    check_unknown_keys(raw, EXIT_LOGIC_KEYS, "exit_logic",
                       error=DefinitionError)
    if "rules" not in raw:
        raise DefinitionError(
            "exit_logic: отсутствует 'rules' (список правил выхода)")
    rules = raw["rules"]
    if not isinstance(rules, list) or \
            not (1 <= len(rules) <= MAX_LOGIC_ITEMS):
        raise DefinitionError(
            f"exit_logic.rules: ожидается список от 1 до "
            f"{MAX_LOGIC_ITEMS} правил")
    seen_rule_ids = set()
    seen_instances = set()
    validated_rules = []
    for index, rule in enumerate(rules):
        where = f"exit_logic.rules[{index}]"
        require_mapping(rule, where, error=DefinitionError)
        check_unknown_keys(rule, RULE_KEYS, where, error=DefinitionError)
        for key in ("rule_id", "instance_id", "priority"):
            if key not in rule:
                raise DefinitionError(f"{where}: отсутствует '{key}'")
        rule_id = require_id(rule["rule_id"], f"{where}.rule_id",
                             error=DefinitionError)
        if rule_id in seen_rule_ids:
            raise DefinitionError(
                f"exit_logic.rules: дубликат rule_id {rule_id!r}")
        seen_rule_ids.add(rule_id)
        instance_id = require_id(rule["instance_id"],
                                 f"{where}.instance_id",
                                 error=DefinitionError)
        if instance_id in seen_instances:
            raise DefinitionError(
                f"exit_logic.rules: экземпляр {instance_id!r} использован "
                "в нескольких правилах (одно правило выхода на "
                "экземпляр)")
        seen_instances.add(instance_id)
        subject = None
        for block in blocks:
            if block.instance_id == instance_id:
                subject = block
                break
        if subject is None:
            raise DefinitionError(
                f"{where} ({rule_id}): ссылка на неизвестный экземпляр "
                f"блока {instance_id!r}")
        if subject.role is not BlockRole.EXIT_RULE:
            raise DefinitionError(
                f"{where} ({rule_id}): правила выхода ссылаются только "
                f"на экземпляры роли exit_rule; {instance_id!r} имеет "
                f"роль {subject.role.value}")
        priority = require_int(rule["priority"], f"{where}.priority",
                               minimum=0, maximum=1000,
                               error=DefinitionError)
        validated_rules.append({"rule_id": rule_id,
                                "instance_id": instance_id,
                                "priority": priority})
    return {"rules": validated_rules}


def _validate_constraints(raw: Any) -> dict:
    require_mapping(raw, "constraints", error=DefinitionError)
    check_unknown_keys(raw, CONSTRAINT_KEYS, "constraints",
                       error=DefinitionError)
    result: "dict[str, Any]" = {}
    for key in sorted(CONSTRAINT_KEYS):
        if key in raw:
            result[key] = require_bool(raw[key], f"constraints.{key}",
                                       error=DefinitionError)
    if not result:
        raise DefinitionError(
            "constraints: пустой объект недопустим — задайте "
            "long_only и/или requires_calendar")
    return result


def _validate_data_requirements(raw: Any) -> dict:
    require_mapping(raw, "data_requirements", error=DefinitionError)
    check_unknown_keys(raw, DATA_REQUIREMENT_KEYS, "data_requirements",
                       error=DefinitionError)
    result: "dict[str, Any]" = {}
    if "min_history_candles" in raw:
        result["min_history_candles"] = require_int(
            raw["min_history_candles"], "data_requirements."
            "min_history_candles", minimum=1,
            error=DefinitionError)
    if not result:
        raise DefinitionError(
            "data_requirements: пустой объект недопустим — задайте "
            "min_history_candles")
    return result


def _validate_display_metadata(raw: Any) -> dict:
    """Метаданные отображения (ТЗ §9): валидируются структурно, в
    идентичность НЕ входят (validators.materiality)."""
    from validators.materiality import DISPLAY_FIELD_KEYS
    require_mapping(raw, DISPLAY_METADATA_KEY, error=DefinitionError)
    if not raw:
        raise DefinitionError(
            f"{DISPLAY_METADATA_KEY}: пустой объект недопустим")
    from validators.ids import require_strategy_param_name
    result: "dict[str, Any]" = {}
    for param_name, metadata in raw.items():
        require_strategy_param_name(
            param_name, f"{DISPLAY_METADATA_KEY} key",
            error=DefinitionError)
        require_mapping(metadata,
                        f"{DISPLAY_METADATA_KEY}[{param_name}]",
                        error=DefinitionError)
        check_unknown_keys(
            metadata, DISPLAY_FIELD_KEYS,
            f"{DISPLAY_METADATA_KEY}[{param_name}]",
            error=DefinitionError)
        for key in sorted(DISPLAY_FIELD_KEYS):
            if key not in metadata:
                raise DefinitionError(
                    f"{DISPLAY_METADATA_KEY}[{param_name}]: отсутствует "
                    f"'{key}' (полный набор полей отображения ТЗ §9 "
                    "обязателен)")
        require_str(metadata["display_name"],
                    f"{DISPLAY_METADATA_KEY}[{param_name}].display_name",
                    max_len=128, error=DefinitionError)
        require_str(metadata["description"],
                    f"{DISPLAY_METADATA_KEY}[{param_name}].description",
                    max_len=512, error=DefinitionError)
        require_str(metadata["category"],
                    f"{DISPLAY_METADATA_KEY}[{param_name}].category",
                    max_len=64, error=DefinitionError)
        require_bool(metadata["simple_visible"],
                     f"{DISPLAY_METADATA_KEY}[{param_name}].simple_visible",
                     error=DefinitionError)
        require_bool(
            metadata["advanced_visible"],
            f"{DISPLAY_METADATA_KEY}[{param_name}].advanced_visible",
            error=DefinitionError)
        require_int(metadata["display_order"],
                    f"{DISPLAY_METADATA_KEY}[{param_name}].display_order",
                    minimum=0, maximum=10000, error=DefinitionError)
        require_str(metadata["unit"],
                    f"{DISPLAY_METADATA_KEY}[{param_name}].unit",
                    max_len=32, allow_empty=True, error=DefinitionError)
        require_str(metadata["help_text"],
                    f"{DISPLAY_METADATA_KEY}[{param_name}].help_text",
                    max_len=1024, allow_empty=True,
                    error=DefinitionError)
        result[param_name] = dict(metadata)
    return result

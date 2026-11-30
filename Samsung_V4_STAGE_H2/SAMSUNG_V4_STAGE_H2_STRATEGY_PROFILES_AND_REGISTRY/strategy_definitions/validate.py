# strategy_definitions/validate.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Проверка ссылок definition против реестра блоков и сборка union-набора
# параметров стратегии.
#
# РЕШЕНИЕ О ИМЕНАХ ПАРАМЕТРОВ (зафиксировано в документации):
#   * параметры экземпляров блоков получают имена
#     "<instance_id>.<param_name>" — два экземпляра одного блока не
#     конфликтуют, а структура стратегии (переименование экземпляра)
#     законно входит в identity через config_hash;
#   * параметры уровня definition — простые имена без точек;
#   * operand_param условия ссылается либо на параметр уровня
#     definition, либо на параметр ТОГО ЖЕ экземпляра блока
#     (межэкземплярные сравнения — задача Decision Engine, H.5);
#   * weight_param scoring-группы — только параметр уровня definition
#     (float, minimum >= 0).

from __future__ import annotations

from typing import Any, Mapping, Tuple

from validators.errors import DefinitionError
from validators.ids import split_strategy_param_name

from .model import BlockRole, DefinitionDocument
from compat import stage_a_bridge
from block_registry.registry import BlockRegistry


def collect_param_universe(
        document: DefinitionDocument,
        registry: BlockRegistry) -> "dict[str, dict]":
    """Union-набор ParamSpec-описаний стратегии (dict-форма, Stage A).

    Ключ — имя параметра в union-наборе:
      "<instance_id>.<param>" для параметров экземпляров блоков,
      "<param>" для объявлений уровня definition.
    Возвращает НОВЫЙ dict: {union_name: canonical_spec_dict}.
    """
    universe: "dict[str, dict]" = {}
    for block in document.blocks:
        try:
            registration = registry.require(
                block.block_id, block.block_version)
        except Exception as exc:
            from validators.errors import RegistryError
            if isinstance(exc, RegistryError):
                raise DefinitionError(
                    f"{document.strategy_id}: definition ссылается на "
                    f"незарегистрированный блок/версию "
                    f"({block.block_id}:{block.block_version}): {exc}"
                    ) from exc
            raise
        for spec in registration.param_specs:
            union_name = f"{block.instance_id}.{spec['name']}"
            if union_name in universe:
                raise DefinitionError(
                    f"{document.strategy_id}: конфликт имён параметров: "
                    f"{union_name!r} уже объявлен")
            universe[union_name] = dict(spec)
    for spec in document.parameters:
        name = spec["name"]
        if name in universe:
            raise DefinitionError(
                f"{document.strategy_id}: конфликт имён параметров: "
                f"{name!r} уже объявлен экземпляром блока")
        universe[name] = dict(spec)
    return universe


def collect_required_params(
        document: DefinitionDocument,
        registry: BlockRegistry) -> "Tuple[str, ...]":
    """Имена ОБЯЗАТЕЛЬНЫХ параметров (required=true) union-набора."""
    universe = collect_param_universe(document, registry)
    return tuple(sorted(
        name for name, spec in universe.items() if spec.get("required", True)))


def validate_references(document: DefinitionDocument,
                        registry: BlockRegistry) -> "dict[str, dict]":
    """Проверка ВСЕХ ссылок definition против реестра (fail-closed).

    Проверяется:
      * каждый (block_id, block_version) зарегистрирован;
      * семейство exit_rule/risk_declaration корректно используется;
      * operand_param каждого условия объявлен (уровень definition
        или ТОТ ЖЕ экземпляр блока);
      * weight_param каждой scoring-группы — параметр уровня definition
        с типом float и minimum >= 0;
      * display_metadata ссылается только на объявленные параметры.

    Возвращает union-набор параметров (см. collect_param_universe).
    """
    universe = collect_param_universe(document, registry)

    # Ссылки на блоки уже разрешены collect_param_universe (registry.require).
    # Дополнительно: risk_declaration-экземпляры не участвуют в logic
    # (это ДЕКЛАРАЦИИ, а не вычислимые условия).
    for block in document.blocks:
        if block.role is BlockRole.RISK_DECLARATION:
            registration = registry.require(
                block.block_id, block.block_version)
            if registration.family.value != "risk_declaration":
                raise DefinitionError(
                    f"{document.strategy_id}: экземпляр "
                    f"{block.instance_id!r} объявлен ролью "
                    "risk_declaration, но блок "
                    f"{block.block_id!r} принадлежит семейству "
                    f"{registration.family.value} (несогласование роли и "
                    "семейства)")

    def _walk(node: Mapping[str, Any], where: str) -> None:
        if "children" in node:
            for index, child in enumerate(node["children"]):
                _walk(child, f"{where}.children[{index}]")
            return
        instance_id = node["instance_id"]
        operand_param = node.get("operand_param")
        if operand_param is None:
            return
        split = split_strategy_param_name(operand_param)
        if split is None:
            if operand_param not in universe:
                raise DefinitionError(
                    f"{where} ({node['condition_id']}): operand_param "
                    f"{operand_param!r} не объявлен в definition (параметры "
                    "уровня definition не содержат такого имени)")
            return
        ref_instance, ref_param = split
        if ref_instance != instance_id:
            raise DefinitionError(
                f"{where} ({node['condition_id']}): operand_param "
                f"{operand_param!r} ссылается на чужой экземпляр "
                f"{ref_instance!r} (условие subject={instance_id!r}); "
                "межэкземплярные ссылки в условиях входа H.2 запрещены "
                "(задача Decision Engine, H.5)")
        if operand_param not in universe:
            raise DefinitionError(
                f"{where} ({node['condition_id']}): блок "
                f"{ref_instance!r} не объявляет параметр {ref_param!r}")

    entry_logic = document.entry_logic or {}
    for index, item in enumerate(entry_logic.get("mandatory", []) or []):
        _walk(item, f"entry_logic.mandatory[{index}]")
    for index, item in enumerate(entry_logic.get("veto", []) or []):
        _walk(item, f"entry_logic.veto[{index}]")
    for index, group in enumerate(
            entry_logic.get("scoring_groups", []) or []):
        weight_param = group["weight_param"]
        if "." in weight_param:
            raise DefinitionError(
                f"entry_logic.scoring_groups[{index}] "
                f"({group['group_id']}): weight_param обязан быть "
                "параметром УРОВНЯ definition (без точки)")
        spec = universe.get(weight_param)
        if spec is None:
            raise DefinitionError(
                f"entry_logic.scoring_groups[{index}] "
                f"({group['group_id']}): weight_param {weight_param!r} "
                "не объявлен в definition")
        if spec.get("param_type") != "float":
            raise DefinitionError(
                f"entry_logic.scoring_groups[{index}] "
                f"({group['group_id']}): weight_param {weight_param!r} "
                "должен иметь тип float")
        minimum = spec.get("minimum")
        if minimum is None or float(minimum) < 0.0:
            raise DefinitionError(
                f"entry_logic.scoring_groups[{index}] "
                f"({group['group_id']}): weight_param {weight_param!r} "
                "обязан иметь minimum >= 0 (веса отрицательными не "
                "бывают)")
        for c_index, condition in enumerate(group["conditions"]):
            _walk(condition,
                  f"entry_logic.scoring_groups[{index}].conditions"
                  f"[{c_index}]")

    exit_logic = document.exit_logic or {}
    for index, rule in enumerate(exit_logic.get("rules", []) or []):
        block = document.block_by_instance(rule["instance_id"])
        if block is None:  # pragma: no cover — проверено в from_mapping
            raise DefinitionError(
                f"exit_logic.rules[{index}]: неизвестный экземпляр")
        registration = registry.require(block.block_id, block.block_version)
        if registration.family.value != "position_management_exit":
            raise DefinitionError(
                f"exit_logic.rules[{index}] ({rule['rule_id']}): блок "
                f"{block.block_id!r} принадлежит семейству "
                f"{registration.family.value}, а роль exit_rule "
                "требует семейства position_management_exit")

    display_metadata = document.display_metadata or {}
    for param_name in display_metadata:
        if param_name not in universe:
            raise DefinitionError(
                f"{document.strategy_id}: display_metadata ссылается на "
                f"необъявленный параметр {param_name!r} (метаданные "
                "отображения возможны только для реальных параметров "
                "стратегии)")

    # Финальная проверка: развёртывание union-набора в ParamSpec Stage A
    # должно succeed (все объявления домена совместимы с принятым API).
    specs = []
    for name in sorted(universe):
        spec = dict(universe[name])
        specs.append((name, spec))
    try:
        stage_a_bridge.param_specs_from_dicts(
            [spec for _, spec in specs],
            name_override=None)
        # Развёртка с union-именами (переопределение имени каждого spec):
        expanded = []
        for union_name, spec in specs:
            spec_with_union_name = dict(spec)
            spec_with_union_name["name"] = union_name
            expanded.append(spec_with_union_name)
        stage_a_bridge.param_specs_from_dicts(expanded)
    except Exception as exc:
        raise DefinitionError(
            f"{document.strategy_id}: union-набор параметров отклонён "
            f"публичным API Stage A: {exc}") from exc
    return universe


def stage_a_specs(document: DefinitionDocument,
                  registry: BlockRegistry) -> tuple:
    """Union-набор параметров в виде кортежа ParamSpec Stage A."""
    universe = validate_references(document, registry)
    expanded = []
    for union_name in sorted(universe):
        spec = dict(universe[union_name])
        spec["name"] = union_name
        expanded.append(spec)
    return stage_a_bridge.param_specs_from_dicts(expanded)

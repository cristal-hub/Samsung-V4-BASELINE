# strategy_passports/builder.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2 (+ ИСПРАВЛЕНИЕ H.2.1).
# Strategy Passport — машинно-читаемый паспорт стратегии (ТЗ H.2 §7).
#
# ИЗМЕНЕНИЕ H.2.1 (DEEP IMMUTABILITY, ТЗ H.2.1 §5):
#   Ранее @dataclass(frozen=True) защищал только САМО поле payload: nested
#   dict/list (blocks, param_specs, compatible_profiles, entry_exit_summary,
#   logic_components, constraints, data_requirements, required_params,
#   optional_params, supported_engines) оставались изменяемыми — паспорт
#   можно было испортить на месте, при этом свойство passport_sha256
#   продолжало возвращать СТАРЫЙ hash (аудит H.2.1, пробы B1–B5). Теперь
#   payload рекурсивно заморожен (validators.immutability.deep_freeze) в
#   __post_init__ — запись в ЛЮБОЙ уровень вложенности невозможна, stale-
#   hash-сценарий закрыт на уровне объекта; as_dict() возвращает
#   независимую ОБЫЧНУЮ JSON-совместимую копию (jsonable_copy).
#   verify_passport()/verify_passport_sha256_integrity() работают без
#   изменений; формат и passport_sha256 НЕ изменились (golden-якоря D4).
#
# ГАРАНТИИ:
#   * Паспорт формируется ДЕТЕРМИНИРОВАННО: одинаковые (definition,
#     реестр) -> побитово одинаковый канонический паспорт и одинаковый
#     passport_sha256;
#   * изменение definition, версии блока или материальной части
#     контракта отражается в идентичности паспорта (definition_sha256,
#     block_catalog_sha256, param_specs);
#   * supported_engines = ПЕРЕСЕЧЕНИЕ подтверждённых движков по ВСЕМ
#     блокам стратегии. В Stage H.2 endorsements отсутствуют ->
#     supported_engines=[] и engine_support_status="NOT_PROVEN"
#     (запрет ложной совместимости, ТЗ §6/§7).
#
# Схема: strategy_passport_v1 (STRATEGY_PASSPORT_SPECIFICATION.md).

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from validators.canonical import canonical_sha256
from validators.errors import PassportError
from validators.immutability import deep_freeze, jsonable_copy

from block_registry.model import BlockStatus
from block_registry.registry import BlockRegistry
from strategy_definitions.model import DefinitionDocument
from strategy_definitions.validate import (
    collect_required_params,
    collect_param_universe,
    validate_references,
)

PASSPORT_SCHEMA_VERSION = "strategy_passport_v1"

PASSPORT_KEYS = frozenset({
    "schema_version", "strategy_id", "strategy_version", "family",
    "definition_sha256", "block_catalog_version", "block_catalog_sha256",
    "blocks", "param_specs", "required_params", "optional_params",
    "compatible_profiles", "activation_mode", "constraints",
    "data_requirements", "entry_exit_summary", "logic_components",
    "supported_engines", "engine_support_status", "passport_sha256",
})


@dataclass(frozen=True)
class StrategyPassport:
    """Иммутабельный Strategy Passport (strategy_passport_v1).

    H.2.1: payload хранится рекурсивно замороженным (mappingproxy/tuple
    на каждом уровне); любая попытка записи — TypeError/AttributeError.
    self-hash (passport_sha256) поэтому не может разойтись с содержимым
    объекта: изменить содержимое без пересоздания объекта невозможно.
    """
    payload: Mapping[str, Any]

    def __post_init__(self) -> None:
        # Рекурсивная заморозка payload (ТЗ H.2.1 §5). Применяется на
        # ЛЮБОМ пути создания: build_passport(), from_mapping(), прямой
        # конструктор. Контейнеры пересоздаются — ссылки звонившего не
        # разделяются с паспортом; не-JSON значения и циклы отклоняются
        # (fail-closed, ImmutabilityError).
        object.__setattr__(self, "payload", deep_freeze(self.payload))

    def as_dict(self) -> dict:
        """Независимая JSON-совместимая копия payload (обычные dict/list)."""
        return jsonable_copy(self.payload)

    @property
    def passport_sha256(self) -> str:
        return self.payload["passport_sha256"]

    @property
    def definition_sha256(self) -> str:
        return self.payload["definition_sha256"]

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "StrategyPassport":
        from validators.require import require_mapping, check_unknown_keys
        require_mapping(mapping, "strategy passport", error=PassportError)
        check_unknown_keys(mapping, PASSPORT_KEYS, "strategy passport",
                           error=PassportError)
        for key in sorted(PASSPORT_KEYS):
            if key not in mapping:
                raise PassportError(
                    f"strategy passport: отсутствует обязательное поле "
                    f"'{key}'")
        return cls(dict(mapping))


def build_passport(document: DefinitionDocument,
                   registry: BlockRegistry) -> StrategyPassport:
    """Детерминированная сборка паспорта из definition + реестра.

    Валидация ссылок выполняется ОБЯЗАТЕЛЬНО (validate_references) —
    паспорт не создаётся для definition с неразрешёнными ссылками.
    """
    universe = validate_references(document, registry)

    blocks_payload = []
    for block in sorted(document.blocks, key=lambda b: b.instance_id):
        registration = registry.require(block.block_id, block.block_version)
        blocks_payload.append({
            "instance_id": block.instance_id,
            "block_id": block.block_id,
            "block_version": block.block_version,
            "role": block.role.value,
            "family": registration.family.value,
            "status": registration.status.value,
            "stateful": registration.stateful,
        })

    param_specs = []
    required_params = []
    optional_params = []
    for union_name in sorted(universe):
        spec = dict(universe[union_name])
        spec["name"] = union_name
        param_specs.append(spec)
        if spec.get("required", True):
            required_params.append(union_name)
        else:
            optional_params.append(union_name)

    # Пересечение подтверждённых движков по ВСЕМ блокам стратегии.
    engine_sets = []
    for block in document.blocks:
        registration = registry.require(block.block_id, block.block_version)
        engine_sets.append(set(registration.engine_ids)
                           if registration.engine_supported else set())
    common_engines = sorted(set.intersection(*engine_sets)) \
        if engine_sets else []
    engine_support_status = ("PROVEN_FOR_LISTED_ENGINES"
                             if common_engines else "NOT_PROVEN")

    logic_components = []
    for block in sorted(document.blocks, key=lambda b: b.instance_id):
        registration = registry.require(block.block_id, block.block_version)
        logic_components.append({
            "instance_id": block.instance_id,
            "block_id": block.block_id,
            "role": block.role.value,
            "purpose": registration.purpose,
            "required_history_hint": registration.required_history_hint,
        })

    catalog_versions = list(registry.catalog_versions())
    passport_payload: "dict[str, Any]" = {
        "schema_version": PASSPORT_SCHEMA_VERSION,
        "strategy_id": document.strategy_id,
        "strategy_version": document.strategy_version,
        "family": document.family,
        "definition_sha256": document.definition_sha256(),
        "block_catalog_version": catalog_versions,
        "block_catalog_sha256": registry.catalog_sha256(),
        "blocks": blocks_payload,
        "param_specs": param_specs,
        "required_params": required_params,
        "optional_params": optional_params,
        "compatible_profiles": {
            "schema_version": "parameter_profile_v1",
            "strategy_id": document.strategy_id,
            "strategy_version": document.strategy_version,
            "binding_rule": ("profile.strategy_id и profile.strategy_version "
                             "обязаны совпадать с паспортом; один definition "
                             "поддерживает несколько независимых профилей"),
        },
        "activation_mode": "REGRESSION_ONLY",
        "constraints": jsonable_copy(dict(document.constraints or {})),
        "data_requirements": jsonable_copy(
            dict(document.data_requirements or {})),
        "entry_exit_summary": document.entry_exit_summary(),
        "logic_components": logic_components,
        "supported_engines": common_engines,
        "engine_support_status": engine_support_status,
    }
    passport_payload["passport_sha256"] = canonical_sha256(passport_payload)
    return StrategyPassport(passport_payload)

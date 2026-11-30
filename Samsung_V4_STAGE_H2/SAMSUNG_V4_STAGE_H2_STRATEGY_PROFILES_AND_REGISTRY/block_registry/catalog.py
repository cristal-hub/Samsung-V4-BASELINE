# block_registry/catalog.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Каталоги блоков: строгая загрузка документов каталога и начальный
# каталог (block_catalog_initial_v1 — 31 блок ТЗ §6, все SPECIFIED).
#
# Каталог — ДОКУМЕНТ; реестр — состояние процесса. Каталог загружается
# в реестр ЯВНО; никакого автосканирования пакетов и автозагрузки нет
# (прецедент явной регистрации Stage A: strategies/__init__.py).

from __future__ import annotations

import os
from typing import Any, Mapping

from validators.canonical import canonical_sha256
from validators.errors import RegistryError
from validators.require import check_unknown_keys, require_mapping

from .model import BLOCK_CATALOG_SCHEMA_VERSION
from .registry import BlockRegistry

_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
INITIAL_CATALOG_FILENAME = "block_catalog_initial_v1.json"

_CATALOG_KEYS = frozenset({"schema_version", "catalog_version",
                           "catalog_kind", "entries"})
_CATALOG_KINDS = frozenset({"initial_catalog_v1", "test_fixtures"})


def load_catalog_document(mapping: Mapping[str, Any]) -> "dict[str, Any]":
    """Строгая проверка документа каталога (fail-closed).

    Возвращает нормализованный документ. Загрузка в реестр — отдельная
    явная операция load_catalog_into_registry().
    """
    require_mapping(mapping, "block catalog", error=RegistryError)
    check_unknown_keys(mapping, _CATALOG_KEYS, "block catalog",
                       error=RegistryError)
    for key in ("schema_version", "catalog_version", "catalog_kind",
                "entries"):
        if key not in mapping:
            raise RegistryError(
                f"block catalog: отсутствует обязательное поле '{key}'")
    if mapping["schema_version"] != BLOCK_CATALOG_SCHEMA_VERSION:
        raise RegistryError(
            "block catalog: schema_version "
            f"{mapping['schema_version']!r} не поддерживается; "
            "поддерживается ровно "
            f"{BLOCK_CATALOG_SCHEMA_VERSION!r} (несовместимые схемы не "
            "предполагаются, прецедент run_spec.py G.2)")
    catalog_version = mapping["catalog_version"]
    if not isinstance(catalog_version, str) or not catalog_version:
        raise RegistryError(
            "block catalog: catalog_version обязан быть непустой строкой")
    kind = mapping["catalog_kind"]
    if kind not in _CATALOG_KINDS:
        raise RegistryError(
            f"block catalog: неизвестный catalog_kind {kind!r}; "
            f"допустимо: {', '.join(sorted(_CATALOG_KINDS))}")
    entries = mapping["entries"]
    if not isinstance(entries, list) or not entries:
        raise RegistryError(
            "block catalog: entries обязан быть непустым списком записей")
    return {
        "schema_version": mapping["schema_version"],
        "catalog_version": catalog_version,
        "catalog_kind": kind,
        "entries": entries,
    }


def load_catalog_into_registry(mapping: Mapping[str, Any],
                               registry: BlockRegistry) -> "list[str]":
    """Явная загрузка каталога в реестр. Возвращает block_id записей.

    catalog_kind=test_fixtures принимается ТОЛЬКО реестром с
    allow_fixtures=True (см. BlockRegistry.register).
    """
    document = load_catalog_document(mapping)
    loaded: "list[str]" = []
    seen_ids = set()
    for index, raw_entry in enumerate(document["entries"]):
        require_mapping(raw_entry, f"catalog.entries[{index}]",
                        error=RegistryError)
        registration = registry.register(
            raw_entry, catalog_version=document["catalog_version"])
        if registration.block_id in seen_ids:
            raise RegistryError(
                f"catalog: дубликат block_id {registration.block_id!r} "
                "внутри каталога (версии одного блока в одном каталоге "
                "не дублируются: разные версии = разные записи с "
                "уникальными version, дубликат той же версии запрещён "
                "реестром)")
        seen_ids.add(registration.block_id)
        loaded.append(registration.block_id)
    return loaded


def catalog_sha256_of(mapping: Mapping[str, Any]) -> str:
    """Детерминированный SHA-256 документа каталога."""
    document = load_catalog_document(mapping)
    return canonical_sha256(document)


def initial_catalog_mapping() -> "dict[str, Any]":
    """Начальный каталог (пакетные данные, поставляется с H.2).

    Читается файл, РАСПОЛОЖЕННЫЙ рядом с модулем (пакетный ресурс);
    окружение и внешние пути не используются.
    """
    import json
    path = os.path.join(_DATA_DIR, INITIAL_CATALOG_FILENAME)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise RegistryError(
            "block_catalog_initial_v1.json: некорректный формат пакета")
    return data


def register_initial_catalog(registry: BlockRegistry) -> "list[str]":
    """Загрузка начального каталога (31 блок ТЗ §6, все SPECIFIED)."""
    return load_catalog_into_registry(initial_catalog_mapping(), registry)


def initial_catalog_sha256() -> str:
    return catalog_sha256_of(initial_catalog_mapping())

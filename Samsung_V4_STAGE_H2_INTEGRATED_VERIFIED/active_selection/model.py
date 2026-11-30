# active_selection/model.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2 (+ ИСПРАВЛЕНИЕ H.2.1).
# Запись назначения активного профиля (Active Selection, MANUAL).
#
# ИЗМЕНЕНИЕ H.2.1 (DEEP IMMUTABILITY, ТЗ H.2.1 §6):
#   Поле scope вообще не защищалось (никакого __post_init__): запись
#   record.scope['figi'] / scope.update(...) изменяли запись НА МЕСТЕ
#   (аудит H.2.1, пробы D1/D2) — при иммутабельном журнале это ломало
#   целостность истории переключений. Теперь scope рекурсивно заморожен
#   (deep_freeze); as_dict() отдаёт независимую ОБЫЧНУЮ JSON-копию
#   (jsonable_copy). Формат записи и её поля НЕ изменились.
#
# ТЗ H.2 §8: реализуется ТОЛЬКО режим MANUAL. ADAPTIVE, автоматическое
# переключение, Market Context Engine, Instrument Analyzer, Market
# Scanner, Portfolio Manager — СОЗНАТЕЛЬНО НЕ РЕАЛИЗОВАНЫ (последующие
# этапы); контракт записи уже совместим с ними (поле selection_mode).
#
# Гарантии:
#   * запись ИММУТАБЕЛЬНА и машиночитаема;
#   * неизвестная стратегия/профиль/версия -> отказ (в manager);
#   * отсутствие корректного назначения -> NoActiveSelectionError,
#     НИКОГДА не случайный профиль;
#   * activated_at_utc — ТОЛЬКО метаданные (не входит в identity).

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any, Mapping, Optional

from validators.canonical import validate_json_value
from validators.errors import SelectionError
from validators.immutability import deep_freeze, jsonable_copy
from validators.ids import require_id, require_iso_utc, require_semver
from validators.require import (
    check_unknown_keys,
    require_mapping,
    require_str,
)

SELECTION_SCHEMA_VERSION = "active_selection_v1"
SELECTION_MODE_MANUAL = "MANUAL"
SUPPORTED_SELECTION_MODES = (SELECTION_MODE_MANUAL,)

RECORD_KEYS = frozenset({
    "schema_version", "selection_id", "selection_mode", "strategy_id",
    "strategy_version", "profile_id", "profile_version", "scope",
    "profile_hash", "profile_content_sha256", "config_hash",
    "activated_at_utc", "activated_by",
})
SCOPE_KEYS = frozenset({"scope_type", "figi", "ticker"})


class ScopeType(str, enum.Enum):
    GLOBAL = "GLOBAL"                # платформенное назначение по умолчанию
    INSTRUMENT = "INSTRUMENT"        # назначение конкретному инструменту


def _validate_scope(scope: Any) -> dict:
    require_mapping(scope, "selection scope", error=SelectionError)
    check_unknown_keys(scope, SCOPE_KEYS, "selection scope",
                       error=SelectionError)
    scope_type = scope.get("scope_type")
    try:
        scope_enum = ScopeType(scope_type)
    except ValueError as exc:
        raise SelectionError(
            f"scope.scope_type: неизвестный тип {scope_type!r}; допустимо: "
            + ", ".join(t.value for t in ScopeType)) from exc
    if scope_enum is ScopeType.GLOBAL:
        if scope.get("figi") is not None or scope.get("ticker") is not None:
            raise SelectionError(
                "scope: GLOBAL-назначение не должно содержать figi/ticker "
                "(инструментальные поля — только у INSTRUMENT)")
        return {"scope_type": ScopeType.GLOBAL.value}
    figi = require_str(scope.get("figi"), "scope.figi", max_len=64,
                       error=SelectionError)
    ticker = require_str(scope.get("ticker"), "scope.ticker", max_len=64,
                         error=SelectionError)
    return {"scope_type": ScopeType.INSTRUMENT.value,
            "figi": figi, "ticker": ticker}


@dataclass(frozen=True)
class SelectionRecord:
    """Иммутабельная запись назначения активного профиля."""
    selection_id: str                 # "SEL-000001", назначает журнал
    selection_mode: str               # ровно "MANUAL" в Stage H.2
    strategy_id: str
    strategy_version: str
    profile_id: str
    profile_version: str
    scope: Mapping[str, Any]
    profile_hash: str
    profile_content_sha256: str
    config_hash: str
    activated_at_utc: str             # метаданные
    activated_by: str                 # "manual"

    def as_dict(self) -> dict:
        """Независимая JSON-совместимая копия записи (обычные dict/list;
        H.2.1: jsonable_copy — изменение копии не влияет на запись)."""
        return {
            "schema_version": SELECTION_SCHEMA_VERSION,
            "selection_id": self.selection_id,
            "selection_mode": self.selection_mode,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "profile_id": self.profile_id,
            "profile_version": self.profile_version,
            "scope": jsonable_copy(self.scope),
            "profile_hash": self.profile_hash,
            "profile_content_sha256": self.profile_content_sha256,
            "config_hash": self.config_hash,
            "activated_at_utc": self.activated_at_utc,
            "activated_by": self.activated_by,
        }

    def __post_init__(self) -> None:
        # Глубокая (рекурсивная) неизменяемость scope (исправление H.2.1,
        # ТЗ §6): раньше поле вообще не защищалось — запись из внешнего
        # mapping разделялась с записью журнала. Теперь scope заморожен
        # на всех уровнях (mappingproxy/tuple); запись невозможна.
        object.__setattr__(self, "scope", deep_freeze(self.scope))

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "SelectionRecord":
        """Строгая сборка записи (fail-closed)."""
        require_mapping(mapping, "selection record", error=SelectionError)
        validate_json_value(mapping, "selection record")
        check_unknown_keys(mapping, RECORD_KEYS, "selection record",
                           error=SelectionError)
        for key in sorted(RECORD_KEYS):
            if key not in mapping:
                raise SelectionError(
                    f"selection record: отсутствует обязательное поле "
                    f"'{key}'")
        if mapping["schema_version"] != SELECTION_SCHEMA_VERSION:
            raise SelectionError(
                "selection record: schema_version "
                f"{mapping['schema_version']!r} не поддерживается; "
                "поддерживается ровно "
                f"{SELECTION_SCHEMA_VERSION!r}")
        selection_mode = mapping["selection_mode"]
        if selection_mode not in SUPPORTED_SELECTION_MODES:
            raise SelectionError(
                f"selection_mode {selection_mode!r} не поддерживается в "
                f"Stage H.2; реализован только {SELECTION_MODE_MANUAL!r} "
                "(ADAPTIVE и автоматическое переключение появятся в "
                "последующих этапах)")
        selection_id = mapping["selection_id"]
        if not isinstance(selection_id, str) or \
                not selection_id.startswith("SEL-") or \
                not selection_id[4:].isdigit() or len(selection_id) > 16:
            raise SelectionError(
                f"selection_id {selection_id!r}: ожидается 'SEL-<номер>'")
        config_hash = mapping["config_hash"]
        profile_hash = mapping["profile_hash"]
        profile_stamp = mapping["profile_content_sha256"]
        for name, value in (("config_hash", config_hash),
                            ("profile_hash", profile_hash),
                            ("profile_content_sha256", profile_stamp)):
            if not isinstance(value, str) or len(value) != 64 or \
                    any(ch not in "0123456789abcdef" for ch in value):
                raise SelectionError(
                    f"selection record.{name}: ожидается SHA-256 "
                    f"hexdigest (64 hex-символа); получено {value!r}")
        return cls(
            selection_id=selection_id,
            selection_mode=selection_mode,
            strategy_id=require_id(mapping["strategy_id"], "strategy_id",
                                   error=SelectionError),
            strategy_version=require_semver(mapping["strategy_version"],
                                            "strategy_version",
                                            error=SelectionError),
            profile_id=require_id(mapping["profile_id"], "profile_id",
                                  error=SelectionError),
            profile_version=require_semver(mapping["profile_version"],
                                           "profile_version",
                                           error=SelectionError),
            scope=_validate_scope(mapping["scope"]),
            profile_hash=profile_hash,
            profile_content_sha256=profile_stamp,
            config_hash=config_hash,
            activated_at_utc=require_iso_utc(mapping["activated_at_utc"],
                                             "activated_at_utc",
                                             error=SelectionError),
            activated_by=require_str(mapping["activated_by"],
                                     "activated_by", max_len=64,
                                     error=SelectionError),
        )

    def scope_key(self) -> "tuple":
        """Ключ области назначения для поиска."""
        if self.scope["scope_type"] == ScopeType.GLOBAL.value:
            return ("GLOBAL", None, None)
        return ("INSTRUMENT", self.scope["figi"], self.scope["ticker"])

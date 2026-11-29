# research/run_spec.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.2.
# RESEARCH RUN ADAPTER & HISTORICAL PIPELINE INTEGRATION.
#
# ResearchRunSpec — ЕДИНЫЙ объект, описывающий полный исторический
# прогон (ТЗ Stage G.2 §5):
#
#   1. engine_profile_id       — идентификатор профиля Stage G;
#   2. legacy_entry_profile    — идентификатор исторического профиля
#                                 входа Stage A (SANDBOX_TEST /
#                                 TECH_CHECK / CONSERVATIVE);
#   3. instrument identity     — FIGI и ticker;
#   4. initial_cash;
#   5. lot_size;
#   6. contract_multiplier;
#   7. календарь торговых сессий — РЕЖИМ участия календаря в прогоне
#                                 (ABSENT/PRESENT) + ожидаемый отпечаток;
#                                 сам объект календаря НЕ дублируется:
#                                 единственный источник — принятая
#                                 конфигурация фида Stage E (§9);
#   8. data_source_id          — идентификатор/описание источника данных;
#   9. параметры идентификации набора данных — ожидаемый data_sha256
#                                 (если задан — обязана совпасть);
#  10. версия схемы ResearchRunSpec.
#
# ПРИНЦИП БЕЗ ДУБЛИРОВАНИЯ (ТЗ §5):
#   Spec НЕ создаёт параллельной системы параметров. FIGI/ticker/
#   initial_cash/lot_size/contract_multiplier в spec — это ЗАЯВЛЕННАЯ
#   ИДЕНТИЧНОСТЬ прогона: адаптер сверяет её с РАЗРЕШЁННЫМ профилем
#   Stage G (fail-closed при расхождении). Единственный источник
#   параметров движка — профиль Stage G через ResolvedProfile
#   .to_engine_config(); единственный источник параметров входа —
#   профиль Stage A через build_regression_config(). Spec параметры
#   в движок НЕ передаёт и переопределять не может.
#
# FAIL-CLOSED (ТЗ §5): неизвестный профиль, отсутствующее обязательное
#   поле, недопустимое значение, противоречивые настройки —
#   ResearchSpecError / ResearchCompatibilityError; никакой подстановки
#   «разумных» значений по умолчанию.
#
# ДЕТЕРМИНИЗМ: fingerprint() spec не содержит времени, окружения и
#   случайности (run_id и метка создания — уровень sidecar, §7).
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, fields
from typing import Any, Mapping, Optional

from strategies.legacy_samsung_v4.profiles import PROFILE_NAMES

from .validation import (
    ResearchSpecError,
    require_one_of,
    require_optional_sha256,
    require_positive_int,
    require_positive_number,
    require_str,
)

# Версия схемы ResearchRunSpec (ТЗ §5 поле 10).
RESEARCH_RUN_SPEC_SCHEMA_VERSION = "research_run_spec_v1"

# Режимы участия календаря (ТЗ §5 поле 7, §9).
CALENDAR_MODE_ABSENT = "ABSENT"
CALENDAR_MODE_PRESENT = "PRESENT"
CALENDAR_MODES = (CALENDAR_MODE_ABSENT, CALENDAR_MODE_PRESENT)

# Допустимые исторические профили входа Stage A — ПРИНЯТЫЙ источник
# (strategies/legacy_samsung_v4/profiles.py::PROFILE_NAMES). Копии нет:
# кортеж переэкспортирован как есть.
LEGACY_ENTRY_PROFILES = PROFILE_NAMES


@dataclass(frozen=True)
class ResearchRunSpec:
    """Неизменяемое описание полного исторического прогона (ТЗ §5).

    Создавайте ТОЛЬКО через конструктор или from_mapping(); оба пути
    проводят полную валидацию (validate()), частично валидный spec
    не существует.
    """

    schema_version: str
    engine_profile_id: str
    legacy_entry_profile: str
    figi: str
    ticker: str
    initial_cash: float
    lot_size: int
    contract_multiplier: float
    calendar_mode: str
    calendar_sha256_expected: Optional[str]
    data_source_id: str
    data_sha256_expected: Optional[str]

    # --- валидация ------------------------------------------------------------

    def validate(self) -> None:
        """Полная проверка spec; ЛЮБОЕ нарушение — ResearchSpecError."""
        require_str(self.schema_version, "schema_version", max_len=64)
        if self.schema_version != RESEARCH_RUN_SPEC_SCHEMA_VERSION:
            raise ResearchSpecError(
                "schema_version: поддерживается только "
                f"{RESEARCH_RUN_SPEC_SCHEMA_VERSION!r}; получено "
                f"{self.schema_version!r} (совместимость схем не "
                "подразумевается, fail-closed)")
        require_str(self.engine_profile_id, "engine_profile_id", max_len=64)
        require_one_of(self.legacy_entry_profile, "legacy_entry_profile",
                       LEGACY_ENTRY_PROFILES)
        require_str(self.figi, "figi", max_len=64)
        require_str(self.ticker, "ticker", max_len=64)
        require_positive_number(self.initial_cash, "initial_cash")
        require_positive_int(self.lot_size, "lot_size")
        require_positive_number(self.contract_multiplier,
                                "contract_multiplier")
        require_one_of(self.calendar_mode, "calendar_mode", CALENDAR_MODES)
        expected_cal = require_optional_sha256(
            self.calendar_sha256_expected, "calendar_sha256_expected")
        if self.calendar_mode == CALENDAR_MODE_ABSENT \
                and expected_cal is not None:
            raise ResearchSpecError(
                "противоречивая настройка: calendar_mode=ABSENT, но "
                "calendar_sha256_expected задан; режим без календаря не "
                "может требовать отпечаток календаря (fail-closed)")
        require_str(self.data_source_id, "data_source_id")
        require_optional_sha256(self.data_sha256_expected,
                                "data_sha256_expected")

    # --- детерминированный отпечаток ------------------------------------------

    def canonical_dict(self) -> dict:
        """Канонический словарь spec (для отпечатка и sidecar).

        Содержит ТОЛЬКО явные поля spec; времени/окружения нет.
        """
        return {
            "schema_version": self.schema_version,
            "engine_profile_id": self.engine_profile_id,
            "legacy_entry_profile": self.legacy_entry_profile,
            "figi": self.figi,
            "ticker": self.ticker,
            "initial_cash": repr(float(self.initial_cash)),
            "lot_size": self.lot_size,
            "contract_multiplier": repr(float(self.contract_multiplier)),
            "calendar_mode": self.calendar_mode,
            "calendar_sha256_expected": self.calendar_sha256_expected,
            "data_source_id": self.data_source_id,
            "data_sha256_expected": self.data_sha256_expected,
        }

    def fingerprint(self) -> str:
        """SHA-256 канонического словаря spec (детерминированный).

        Одинаковые настройки дают одинаковый отпечаток; отпечаток
        входит в identity-ядро sidecar (IDENTITY_DESIGN.md).
        """
        payload = json.dumps(self.canonical_dict(), sort_keys=True,
                             separators=(",", ":"), ensure_ascii=True,
                             allow_nan=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    # --- сборка из отображения -------------------------------------------------

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "ResearchRunSpec":
        """Строгая сборка из отображения.

        Fail-closed: отсутствующее обязательное поле ИЛИ неизвестный
        ключ — ResearchSpecError (опечатка ключа не может быть
        молча проигнорирована).
        """
        if not isinstance(mapping, Mapping):
            raise ResearchSpecError(
                "from_mapping: требуется Mapping; получено "
                f"{type(mapping).__name__}")
        known = {f.name for f in fields(cls)}
        provided = set(mapping.keys())
        unknown = sorted(provided - known)
        if unknown:
            raise ResearchSpecError(
                "from_mapping: неизвестные ключи spec (опечатки и "
                "сторонние параметры запрещены): " + ", ".join(unknown))
        missing = sorted(k for k in known if k not in provided)
        if missing:
            raise ResearchSpecError(
                "from_mapping: отсутствуют обязательные поля spec: "
                + ", ".join(missing))
        spec = cls(**{name: mapping[name] for name in known})
        spec.validate()
        return spec

    def __post_init__(self) -> None:
        # Создание через конструктор тоже валидируется: частично
        # валидный spec не существует.
        self.validate()

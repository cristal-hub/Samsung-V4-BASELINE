# strategy_profiles/models.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.
# STRATEGY PROFILES — структуры данных профиля (неизменяемые, fail-closed).
#
# НАЗНАЧЕНИЕ (ТЗ Stage G §4):
#   * ProfileDefinition  — объявление профиля в реестре (id, версия,
#                          полный набор параметров);
#   * ResolvedProfile    — РАЗРЕШЁННЫЙ неизменяемый снимок (§4.7) с
#                          fingerprint'ами (§4.8) и identity-блоком (§7);
#   * to_engine_config() — построение ПРИНЯТОЙ конфигурации симуляции
#                          EngineConfig (Stage E) из разрешённого профиля.
#
# ГРАНИЦЫ ПРОФИЛЯ (обоснование — PARAMETER_INVENTORY.md, PROFILE_SCHEMA.md):
#   Профиль покрывает ТОЛЬКО те параметры исследовательского
#   конфигурационного контура, которые принятым конвейером
#   (BacktestEngine -> HistoricalDataFeed -> RiskIntegration -> Stage D ->
#  Execution/Ledger/Report) реально потребляются и которые можно
#   переключать БЕЗ изменения контрактов Stage A–F:
#     * стратегические параметры защиты (Exit): stop_loss_fraction,
#       take_profit_fraction;
#     * риск-модель (Risk): risk_per_trade_fraction,
#       max_position_notional_fraction — единственный источник Stage D
#       в принятой интеграции (historical_engine/risk_integration.py);
#     * исполнение/издержки (Execution): commission_rate, slippage_rate;
#     * параметры прогона (Run setup, обязательные для ПОЛНОТЫ
#       resolved-снимка: без них цикл не запускается): figi, ticker,
#       initial_cash, lot_size, contract_multiplier,
#       expected_candle_interval_seconds, gap_policy.
#   Параметры ВХОДА (индикаторы/пороги) НЕ включены: стратегия входа
#   зафиксирована принятым контрактом Stage A (legacy-адаптер читает
#   params.json/profiles.py; точки инъекции внешних параметров в
#   принятом коде нет). Изменение потребовало бы правки Stage A —
#   ЗАПРЕЩЕНО ТЗ Stage G (§11). Детали — PARAMETER_INVENTORY.md.
#
# FAIL-CLOSED (ТЗ §5): неизвестный профиль / повреждённое объявление /
#   отсутствующий параметр / неверный тип / недопустимое значение /
#   несовместимость — контролируемые исключения; частично
#   разрешённый профиль НЕ возвращается никогда (resolver атомарен).
# Никакого fallback на другой профиль (§5), никаких скрытых
# переопределений через окружение.
#
# ДЕТЕРМИНИЗМ: в profile_hash и resolved_config_hash НЕ входят время,
#   окружение, случайность, секреты. activated_at_utc — метаданные
#   identity (§7) и осознанно исключены из fingerprint'ов.
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS.

from __future__ import annotations

import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Dict, Mapping

SCHEMA_VERSION = "strategy_profile_v1"

# --- Группы параметров схемы (PROFILE_SCHEMA.md) ---------------------------

STRATEGY_PARAMETER_KEYS = (
    # Exit — защитные уровни позиции (Stage E EngineConfig)
    "stop_loss_fraction",
    "take_profit_fraction",
    # Risk — риск-модель Stage D (источник: EngineConfig -> RiskPolicy)
    "risk_per_trade_fraction",
    "max_position_notional_fraction",
    # Execution — издержки исполнения (Stage E EngineConfig)
    "commission_rate",
    "slippage_rate",
)

RUN_PARAMETER_KEYS = (
    # Run setup — обязательный контекст прогона (полный resolved-снимок)
    "figi",
    "ticker",
    "initial_cash",
    "lot_size",
    "contract_multiplier",
    "expected_candle_interval_seconds",
    "gap_policy",
)

ALL_PARAMETER_KEYS = STRATEGY_PARAMETER_KEYS + RUN_PARAMETER_KEYS

PROFILE_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
PROFILE_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class ProfileError(Exception):
    """Базовое исключение механизма профилей (fail-closed)."""


class ProfileStructureError(ProfileError):
    """Объявление профиля структурно повреждено (не может существовать)."""


class ProfileValidationError(ProfileError):
    """Параметры профиля не проходят валидацию (тип/значение/полнота)."""


class ProfileCompatibilityError(ProfileError):
    """Профиль несовместим с принятой конфигурацией/контрактами."""


class UnknownProfileError(ProfileError):
    """Профиль не найден в реестре. Fallback НЕ выполняется."""


class RegistryIntegrityError(ProfileError):
    """Нарушение целостности реестра (дубликат/повреждение)."""


def _validate_identity(profile_id: Any, profile_version: Any) -> None:
    """Структурная проверка идентификации профиля."""
    if not isinstance(profile_id, str) or not PROFILE_ID_RE.match(profile_id):
        raise ProfileStructureError(
            "profile_id: непустая строка [A-Z][A-Z0-9_]{0,63} требуется; "
            f"получено {profile_id!r}")
    if not isinstance(profile_version, str) \
            or not PROFILE_VERSION_RE.match(profile_version):
        raise ProfileStructureError(
            "profile_version: строка [A-Za-z0-9][A-Za-z0-9._-]{0,63} "
            f"требуется; получено {profile_version!r}")


def _validate_definition_structure(profile_id: Any, profile_version: Any,
                                   parameters: Any) -> None:
    """Структурная проверка объявления профиля (НЕ значений параметров).

    Значения и полнота проверяются на РАЗРЕШЕНИИ (validation.py): это
    позволяет реестру хранить повреждённое внешнее объявление и
    гарантированно ОТКАЗАТЬ запуск на разрешении (ТЗ §5: «повреждённая
    конфигурация -> отказ запуска»), а не при регистрации.
    """
    _validate_identity(profile_id, profile_version)
    if not isinstance(parameters, Mapping):
        raise ProfileStructureError(
            "parameters: отображение (Mapping) требуется; получено "
            f"{type(parameters).__name__}")


@dataclass(frozen=True)
class ProfileDefinition:
    """Объявление профиля в реестре (ТЗ §4.1).

    Структурная валидация — при создании; ВАЛИДАЦИЯ ЗНАЧЕНИЙ И ПОЛНОТА —
    только на разрешении (resolver + validation), поэтому повреждённое
    объявление не способно тихо пройти до запуска.
    """
    profile_id: str
    profile_version: str
    parameters: Mapping[str, Any]
    description: str = ""

    def __post_init__(self) -> None:
        _validate_definition_structure(self.profile_id,
                                       self.profile_version,
                                       self.parameters)
        if not isinstance(self.description, str):
            raise ProfileStructureError(
                "description: строка требуется; получено "
                f"{type(self.description).__name__}")
        # Снимок содержимого: изменение источника после создания
        # разрешённый профиль не затрагивает.
        object.__setattr__(self, "parameters",
                           MappingProxyType(dict(self.parameters)))


@dataclass(frozen=True)
class ResolvedProfile:
    """Неизменяемый разрешённый снимок профиля (ТЗ §4.7, §5, §7).

    Создаётся ТОЛЬКО резолвером (strategy_profiles.resolver) после
    полной валидации и успешного построения EngineConfig. Поля:
      profile_id, profile_version  — идентификация профиля (§7);
      profile_hash                 — SHA-256 канонического объявления
                                     профиля (§4.8);
      resolved_config_hash         — SHA-256 канонического РАЗРЕШЁННОГО
                                     набора параметров; совпадает с
                                     EngineConfig.config_sha256()
                                     разрешённой конфигурации
                                     (calendar=None) — свойство
                                     проверяется тестами Stage G;
      activated_at_utc             — момент активации (ISO-8601, UTC);
                                     метаданные identity (§7), в хеши
                                     НЕ входят;
      parameters                   — полный набор параметров
                                     (неизменяемый).
    """
    profile_id: str
    profile_version: str
    profile_hash: str
    resolved_config_hash: str
    activated_at_utc: str
    parameters: Mapping[str, Any] = field(repr=False)

    def __post_init__(self) -> None:
        _validate_identity(self.profile_id, self.profile_version)
        if not isinstance(self.profile_hash, str) \
                or not re.match(r"^[0-9a-f]{64}$", self.profile_hash):
            raise ProfileStructureError(
                "profile_hash: SHA-256 hexdigest требуется")
        if not isinstance(self.resolved_config_hash, str) \
                or not re.match(r"^[0-9a-f]{64}$",
                                self.resolved_config_hash):
            raise ProfileStructureError(
                "resolved_config_hash: SHA-256 hexdigest требуется")
        if not isinstance(self.activated_at_utc, str) \
                or not self.activated_at_utc:
            raise ProfileStructureError(
                "activated_at_utc: непустая ISO-8601 строка требуется")
        if not isinstance(self.parameters, Mapping):
            raise ProfileStructureError(
                "parameters: отображение требуется")
        object.__setattr__(self, "parameters",
                           MappingProxyType(dict(self.parameters)))

    def to_engine_config(self):
        """Построить ПРИНЯТУЮ EngineConfig (Stage E) из снимка.

        Конфигурация собирается ТОЛЬКО через принятый конструктор
        (все проверки Stage E наследуются). Календарь (Stage E.1)
        профилем не задаётся (не входит в схему v1); разрешение
        выполняется с calendar=None — то же значение, что и в
        канонической принятой конфигурации.
        """
        from historical_engine.models import EngineConfig
        return EngineConfig(
            figi=self.parameters["figi"],
            ticker=self.parameters["ticker"],
            initial_cash=self.parameters["initial_cash"],
            commission_rate=self.parameters["commission_rate"],
            slippage_rate=self.parameters["slippage_rate"],
            stop_loss_fraction=self.parameters["stop_loss_fraction"],
            take_profit_fraction=self.parameters["take_profit_fraction"],
            lot_size=self.parameters["lot_size"],
            contract_multiplier=self.parameters["contract_multiplier"],
            risk_per_trade_fraction=self.parameters[
                "risk_per_trade_fraction"],
            max_position_notional_fraction=self.parameters[
                "max_position_notional_fraction"],
            expected_candle_interval_seconds=self.parameters[
                "expected_candle_interval_seconds"],
            gap_policy=self.parameters["gap_policy"],
            calendar=None,
        )

    def identity_block(self) -> Dict[str, str]:
        """Identity-блок для исследовательской отчётности/диагностики (§7).

        Поля: profile_id, profile_version, profile_hash,
        resolved_config_hash, activated_at_utc. Формат Ledger/отчёта
        Stage E НЕ изменяется; блок предназначен для sidecar-диагностики
        и будущих форматов (см. PROFILE_SWITCHING_DESIGN.md, §5).
        """
        return {
            "profile_id": self.profile_id,
            "profile_version": self.profile_version,
            "profile_hash": self.profile_hash,
            "resolved_config_hash": self.resolved_config_hash,
            "activated_at_utc": self.activated_at_utc,
        }

    def parameters_snapshot(self) -> Dict[str, Any]:
        """Неглубокая копия набора параметров (для sidecar-отчётности)."""
        return dict(self.parameters)

# strategy_profiles/validation.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.
# Валидация профиля: типы, допустимые значения, полнота, совместимость.
#
# ПРАВИЛА (ТЗ Stage G §4.4–4.6, §5):
#   * Полнота: набор параметров содержит РОВНО все 13 ключей схемы v1
#     (PROFILE_SCHEMA.md). Отсутствующий обязательный параметр — ошибка.
#     Неизвестный ключ — ОШИБКА (fail-closed; профили кураторские, тихое
#     игнорирование запрещено).
#   * Типы и значения: ПЕРЕСЕЧЕНИЕ ограничений принятых конструкторов —
#     EngineConfig (historical_engine/models.py, Stage E) и Stage D
#     RiskPolicy (strategy_risk.py, применяемая интеграция
#     historical_engine/risk_integration.py). Правила повторяют
#     принятые проверки ДОСЛОВНО (включая запрет bool как числа);
#     дополнительного ослабления или ужесточения сверх принятых
#     ограничений нет.
#   * Совместимость: решение о совместимости принимает САМ ПРИНЯТЫЙ
#     конструктор EngineConfig на разрешении (resolver строит
#     конфигурацию; любое исключение -> ProfileCompatibilityError,
#     частичный результат не возвращается).
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS.

from __future__ import annotations

import math
from typing import Any, Mapping

from .models import (
    ALL_PARAMETER_KEYS,
    ProfileValidationError,
    RUN_PARAMETER_KEYS,
    SCHEMA_VERSION,
    STRATEGY_PARAMETER_KEYS,
)

# Правила «доли» (0; 1]: Stage D RiskPolicy._validate_fraction
# (строго > 0, <= 1.0). stop_loss_fraction в EngineConfig: (0; 1].
_FRACTION_0_1_KEYS = ("stop_loss_fraction",
                      "risk_per_trade_fraction",
                      "max_position_notional_fraction")
# Правила «издержки» [0; 1): EngineConfig._validate_fraction_01
# (allow_zero=True, < 1.0).
_FRACTION_0_1_EXCL_KEYS = ("commission_rate", "slippage_rate")


def _number(value: Any, key: str) -> float:
    """float с запретом bool (правило Stage E/D: bool НЕ число)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProfileValidationError(
            f"{key}: должно быть числом (bool запрещён); получено "
            f"{type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ProfileValidationError(f"{key}: NaN/Infinity запрещены")
    return result


def validate_profile_parameters(parameters: Mapping[str, Any]) -> None:
    """Проверка полноты, типов и допустимых значений (fail-closed).

    Порядок проверок детерминированный: полнота (состав ключей) ->
    типы/значения по каноническому порядку ALL_PARAMETER_KEYS.
    Никаких умолчаний: отсутствующий ключ — ошибка, не подстановка.
    """
    if not isinstance(parameters, Mapping):
        raise ProfileValidationError(
            "parameters: отображение (Mapping) требуется; получено "
            f"{type(parameters).__name__}")

    keys = set(parameters.keys())
    missing = [k for k in ALL_PARAMETER_KEYS if k not in keys]
    if missing:
        raise ProfileValidationError(
            "профиль неполон: отсутствуют обязательные параметры: "
            + ", ".join(sorted(missing)))
    unknown = sorted(keys - set(ALL_PARAMETER_KEYS))
    if unknown:
        raise ProfileValidationError(
            "профиль содержит неизвестные параметры (fail-closed): "
            + ", ".join(unknown))

    # --- Типы/значения: канонический порядок схемы -------------------
    # figi / ticker: непустые строки (правило EngineConfig.__post_init__)
    for key in ("figi", "ticker"):
        value = parameters[key]
        if not isinstance(value, str) or not value.strip():
            raise ProfileValidationError(
                f"{key}: непустая строка требуется; получено {value!r}")

    # initial_cash / contract_multiplier: конечное число > 0
    # (правило EngineConfig._positive)
    for key in ("initial_cash", "contract_multiplier"):
        result = _number(parameters[key], key)
        if result <= 0.0:
            raise ProfileValidationError(
                f"{key}: должно быть конечным и СТРОГО больше нуля; "
                f"получено {result!r}")

    # lot_size: int > 0 (bool запрещён; правило EngineConfig)
    value = parameters["lot_size"]
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ProfileValidationError(
            f"lot_size: должен быть int > 0; получено {value!r}")

    # expected_candle_interval_seconds: положительный int или None
    # (ЯВНОЕ решение; правило EngineConfig)
    value = parameters["expected_candle_interval_seconds"]
    if value is not None:
        if isinstance(value, bool) or not isinstance(value, int) \
                or value <= 0:
            raise ProfileValidationError(
                "expected_candle_interval_seconds: положительный int "
                f"или None; получено {value!r}")

    # gap_policy: 'REPORT' | 'STRICT' (правило EngineConfig)
    if parameters["gap_policy"] not in ("REPORT", "STRICT"):
        raise ProfileValidationError(
            "gap_policy: должен быть 'REPORT' или 'STRICT'; получено "
            f"{parameters['gap_policy']!r}")

    # commission_rate / slippage_rate: [0; 1) — allow_zero (Stage E)
    for key in _FRACTION_0_1_EXCL_KEYS:
        result = _number(parameters[key], key)
        if result < 0.0 or result >= 1.0:
            raise ProfileValidationError(
                f"{key}: доля в диапазоне [0; 1); получено {result!r}")

    # stop_loss_fraction / risk_per_trade_fraction /
    # max_position_notional_fraction: (0; 1] — Stage E + Stage D
    # (RiskPolicy._validate_fraction: строго > 0, <= 1.0)
    for key in _FRACTION_0_1_KEYS:
        result = _number(parameters[key], key)
        if result <= 0.0 or result > 1.0:
            raise ProfileValidationError(
                f"{key}: доля в диапазоне (0; 1] (Stage D "
                f"RiskPolicy); получено {result!r}")

    # take_profit_fraction: (0; 1] или None (ЯВНОЕ отключение TP)
    value = parameters["take_profit_fraction"]
    if value is not None:
        result = _number(value, "take_profit_fraction")
        if result <= 0.0 or result > 1.0:
            raise ProfileValidationError(
                f"take_profit_fraction: доля в диапазоне (0; 1] или "
                f"None (ЯВНОЕ отключение); получено {result!r}")


def validate_schema_version(schema_version: str) -> None:
    """Совместимость версии схемы (fail-closed; никаких умолчаний)."""
    if schema_version != SCHEMA_VERSION:
        raise ProfileValidationError(
            f"schema_version {schema_version!r} не поддерживается "
            f"(поддерживается ровно {SCHEMA_VERSION!r})")

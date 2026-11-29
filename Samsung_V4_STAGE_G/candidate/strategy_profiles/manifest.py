# strategy_profiles/manifest.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.
# Каноническая сериализация и SHA-256 fingerprint'и профиля (ТЗ §4.8).
#
# КОНВЕНЦИИ — те же, что в принятых этапах (никаких новых форматов):
#   * канонический JSON: sort_keys=True, компактные разделители,
#     ensure_ascii=True, allow_nan=False (аналог canonical_json
#     historical_engine/models.py Stage E);
#   * float -> repr() (кратчайшее круговое представление IEEE-754;
#     тот же приём, что compute_risk_policy_hash Stage D
#     _canonical_fraction_repr и EngineConfig.canonical_dict);
#   * int -> int, None -> null, str -> str (строго по типу);
#   * хеш = hashlib.sha256(canonical.encode('utf-8')).hexdigest().
#
# СОСТАВ ХЕШЕЙ (детерминирован; время/окружение/случайность/секреты
# НЕ входят — свойство проверяется тестами Stage G):
#   profile_hash         — по {schema, profile_id, profile_version,
#                          parameters} (каноническое ОБЪЯВЛЕНИЕ профиля);
#   resolved_config_hash — по каноническому РАЗРЕШЁННОМУ набору
#                          параметров в формате canonical_dict
#                          EngineConfig (включая "calendar_sha256":
#                          None — календарь схемой v1 не задаётся).
#                          Инвариант (проверяется тестами Stage G):
#                          resolved_config_hash ==
#                          ResolvedProfile.to_engine_config()
#                          .config_sha256().
#
# Нельзя создавать ложную уверенность, что профиль применён, если его
# fingerprint не рассчитан (ТЗ §7): ResolvedProfile конструируется
# ТОЛЬКО резолвером, который рассчитывает оба хеша ДО создания снимка;
# конструктор снимка отклоняет отсутствие/неверный формат хешей.
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS.

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from .models import SCHEMA_VERSION

# Порядок ключей resolved-снимка = canonical_dict EngineConfig
# (historical_engine/models.py) с calendar_sha256: None.
_RESOLVED_CANONICAL_KEYS = (
    "figi",
    "ticker",
    "initial_cash",
    "commission_rate",
    "slippage_rate",
    "stop_loss_fraction",
    "take_profit_fraction",
    "lot_size",
    "contract_multiplier",
    "risk_per_trade_fraction",
    "max_position_notional_fraction",
    "expected_candle_interval_seconds",
    "gap_policy",
    "calendar_sha256",
)

_FLOAT_KEYS = frozenset({
    "initial_cash",
    "commission_rate",
    "slippage_rate",
    "stop_loss_fraction",
    "take_profit_fraction",
    "contract_multiplier",
    "risk_per_trade_fraction",
    "max_position_notional_fraction",
})


def canonical_json(payload: Any) -> str:
    """Канонический JSON (sort_keys, компактно, ASCII, без NaN/Inf)."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False)


def sha256_hex(text: str) -> str:
    """SHA-256 hexdigest строки UTF-8."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical_value(key: str, value: Any) -> Any:
    """Каноническое значение поля (repr для float — конвенция Stage D/E).

    None канонизируется как None (nullable-поля схемы:
    take_profit_fraction, expected_candle_interval_seconds) — то же
    соглашение, что EngineConfig.canonical_dict().
    """
    if value is None:
        return None
    if key in _FLOAT_KEYS:
        return repr(float(value))
    return value


def resolved_parameters_canonical_dict(
        parameters: Mapping[str, Any]) -> dict:
    """Канонический словарь разрешённого набора (формат EngineConfig).

    Формат повторяет EngineConfig.canonical_dict() (Stage E):
    float-поля строками repr(), int-поля числами, take_profit_fraction
    и expected_candle_interval_seconds — nullable, calendar_sha256 —
    None (календарь профилем не задаётся в схеме v1).
    """
    missing = [k for k in _RESOLVED_CANONICAL_KEYS[:-1]
               if k not in parameters]
    if missing:
        raise ValueError(
            "набор параметров неполон для канонизации: "
            + ", ".join(sorted(missing)))
    payload = {}
    for key in _RESOLVED_CANONICAL_KEYS:
        if key == "calendar_sha256":
            payload[key] = None
        else:
            payload[key] = _canonical_value(key, parameters[key])
    return payload


def profile_hash(profile_id: str, profile_version: str,
                 parameters: Mapping[str, Any]) -> str:
    """SHA-256 канонического объявления профиля (ТЗ §4.8)."""
    canonical_params = {
        key: _canonical_value(key, parameters[key])
        for key in sorted(parameters)
    }
    payload = {
        "schema": SCHEMA_VERSION,
        "profile_id": profile_id,
        "profile_version": profile_version,
        "parameters": canonical_params,
    }
    return sha256_hex(canonical_json(payload))


def resolved_config_hash(parameters: Mapping[str, Any]) -> str:
    """SHA-256 канонического разрешённого набора параметров.

    Инвариант: совпадает с config_sha256() EngineConfig, построенной
    из этого набора с calendar=None (проверяется тестами Stage G).
    """
    return sha256_hex(
        canonical_json(resolved_parameters_canonical_dict(parameters)))

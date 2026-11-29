# strategy_profiles/registry.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.
# Реестр профилей (ТЗ §4.1) и baseline-профиль (ТЗ §8).
#
# ПРИНЦИПЫ:
#   * Реестр хранит ProfileDefinition; дубликат profile_id — ошибка
#     (тихая замена запрещена: «безопасная точка» и аудит идентичности
#     требуют однозначного соответствия id -> объявление).
#   * Регистрация НЕ выполняет валидацию значений: повреждённое
#     объявление может ЛЕЖАТЬ в реестре, но запуск на нём невозможен —
#     resolver откажет (fail-closed, ТЗ §5). Это осознанный дизайн:
#     коррупция внешних источников обнаруживается на разрешении.
#   * Встроенный профиль РОВНО ОДИН — BASELINE (ТЗ §8): значения
#     в точности совпадают с принятой канонической конфигурацией
#     Stage E (make_engine_config, tests/stage_e_tools.py), паритет
#     доказан тестами Stage G (§10). Никаких новых торговых значений,
#     никакой оптимизации, FORCE_TRADE отсутствует (ТЗ §8, §1).
#   * Тестовые профили (для §9.2 «переключение между двумя тестовыми
#     профилями») регистрируются ТОЛЬКО тестами Stage G и не входят
#     в поставляемый реестр; их значения — синтетические, помечены
#     TEST-ONLY и не являются рекомендацией.
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS.

from __future__ import annotations

from typing import Dict, Optional

from .models import ProfileDefinition, RegistryIntegrityError

# ---------------------------------------------------------------------------
# BASELINE-профиль: ТОЧНЫЕ значения принятой канонической конфигурации
# Stage E (источник: tests/stage_e_tools.py::make_engine_config,
# значения совпадают с конфигурацией всех контрольных сценариев
# Stage E/E.1/F). Значения НЕ изменены и НЕ оптимизированы (§8).
# ---------------------------------------------------------------------------

BASELINE_PROFILE_ID = "BASELINE"
BASELINE_PROFILE_VERSION = "1.0.0"

_BASELINE_PARAMETERS = {
    # --- Exit (Stage E EngineConfig) --------------------------------
    "stop_loss_fraction": 0.02,
    "take_profit_fraction": None,          # TP ЯВНО отключён (Stage E)
    # --- Risk (Stage D через RiskIntegration) -----------------------
    "risk_per_trade_fraction": 0.01,
    "max_position_notional_fraction": 0.5,
    # --- Execution (Stage E EngineConfig) ---------------------------
    "commission_rate": 0.001,
    "slippage_rate": 0.0005,
    # --- Run setup (полный resolved-снимок) --------------------------
    "figi": "TESTFIGI1",
    "ticker": "TEST",
    "initial_cash": 100000.0,
    "lot_size": 10,
    "contract_multiplier": 1.0,
    "expected_candle_interval_seconds": None,   # контроль хронологии
    "gap_policy": "REPORT",
}

BASELINE_PROFILE = ProfileDefinition(
    profile_id=BASELINE_PROFILE_ID,
    profile_version=BASELINE_PROFILE_VERSION,
    parameters=dict(_BASELINE_PARAMETERS),
    description=(
        "Baseline-профиль Stage G: точные значения принятой "
        "канонической конфигурации Stage E (make_engine_config); "
        "паритет с исходной конфигурацией доказан тестами Stage G. "
        "TEST-ONLY инструментальная идентичность (figi/ticker) "
        "унаследована от принятого исследовательского контура."
    ),
)


class ProfileRegistry:
    """Реестр профилей: однозначное соответствие id -> объявление."""

    def __init__(self) -> None:
        self._profiles: Dict[str, ProfileDefinition] = {}

    def register(self, definition: ProfileDefinition) -> None:
        """Зарегистрировать объявление; дубликат id — ошибка."""
        if not isinstance(definition, ProfileDefinition):
            raise RegistryIntegrityError(
                "register: требуется ProfileDefinition; получено "
                f"{type(definition).__name__}")
        if definition.profile_id in self._profiles:
            raise RegistryIntegrityError(
                f"profile_id {definition.profile_id!r} уже зарегистрирован "
                "(тихая замена объявлений запрещена)")
        self._profiles[definition.profile_id] = definition

    def get(self, profile_id: str) -> Optional[ProfileDefinition]:
        """Объявление по id или None (резолвер решает fail-closed)."""
        return self._profiles.get(profile_id)

    def known_profile_ids(self) -> tuple:
        """Кортеж известных id (канонический порядок — сортировка)."""
        return tuple(sorted(self._profiles))

    def __len__(self) -> int:
        return len(self._profiles)


# Дефолтный реестр поставки: ровно один профиль — BASELINE (§8).
DEFAULT_REGISTRY = ProfileRegistry()
DEFAULT_REGISTRY.register(BASELINE_PROFILE)

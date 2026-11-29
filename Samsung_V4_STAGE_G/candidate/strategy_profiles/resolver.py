# strategy_profiles/resolver.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.
# Резолвер профилей: атомарное разрешение в неизменяемый снимок.
#
# ЕДИНЫЙ ИДЕНТИФИКАТОР АКТИВНОГО ПРОФИЛЯ (ТЗ §5):
#   ACTIVE_STRATEGY_PROFILE = "BASELINE"
#   — константа модуля (имя интерфейса из ТЗ; значение по умолчанию
#   baseline, ТЗ §8). Смена активного профиля = изменение константы +
#   перезапуск процесса (безопасная точка — до начала торгового цикла,
#   ТЗ §6). Переключение посреди цикла НЕ поддерживается осознанно
#   (ТЗ §6: «Если безопасное переключение во время работы невозможно
#   без нарушения текущих контрактов, реализовать переключение только
#   через перезапуск»). Профиль применяется к НОВЫМ решениям после
#   старта; активная позиция и открытые ордера сохраняют исходные
#   параметры (доказано тестами Stage G).
#
# FAIL-CLOSED АТОМАРНОСТЬ (ТЗ §5, §9.11):
#   резолвер возвращает ResolvedProfile ТОЛЬКО если ВСЕ шаги прошли:
#     1) profile_id валиден; 2) объявление найдено (Unknown ->
#     UnknownProfileError, БЕЗ fallback); 3) структура объявления
#     цела; 4) полнота/типы/значения ок; 5) ПРИНЯТЫЙ конструктор
#     EngineConfig принял параметры (совместимость) и
#     resolved_config_hash совпал с config_sha256() построенной
#     конфигурации (внутренняя согласованность fingerprint'а).
#   При ЛЮБОЙ ошибке исключение — и НИКАКОГО частичного результата,
#   НИКАКОГО другого профиля, НИКАКОГО кеша «последнего хорошего».
#   Предыдущая рабочая конфигурация сохраняется у владельца
#   (ResolvedProfile неизменяем), ошибка разрешение не трогает.
#
# ОКРУЖЕНИЕ: переменные окружения НЕ читаются (скрытые каналы
#   переопределения запрещены). Активный профиль — только константа
#   модуля или ЯВНЫЙ аргумент resolve_profile().
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS.

from __future__ import annotations

import datetime
from typing import Any, Mapping, Optional

from .manifest import profile_hash, resolved_config_hash
from .models import (
    ProfileCompatibilityError,
    ProfileDefinition,
    ProfileError,
    ProfileStructureError,
    ResolvedProfile,
    UnknownProfileError,
)
from .registry import DEFAULT_REGISTRY, ProfileRegistry
from .validation import validate_profile_parameters

# Единый идентификатор активного профиля (ТЗ §5; пример ТЗ
# «ACTIVE_STRATEGY_PROFILE = "CONSERVATIVE"» — иллюстрация интерфейса).
# Смена значения — изменение этого файла + перезапуск (безопасная
# точка), профиль загружается автоматически при старте.
ACTIVE_STRATEGY_PROFILE = "BASELINE"


def resolve_profile(profile_id: str,
                    registry: Optional[ProfileRegistry] = None,
                    *,
                    activated_at_utc: Optional[str] = None,
                    ) -> ResolvedProfile:
    """Атомарно разрешить профиль в неизменяемый снимок.

    Параметры:
      profile_id        — единый идентификатор профиля (ТЗ §4.2);
      registry          — реестр (по умолчанию DEFAULT_REGISTRY
                          поставки);
      activated_at_utc  — метаданные identity (§7); по умолчанию
                          текущий момент UTC (ISO-8601). В хеши НЕ
                          входит; тесты передают фиксированное
                          значение для детерминизма.

    Возвращает ResolvedProfile (frozen). Ошибка — исключение
    ProfileError; частичные результаты отсутствуют по построению.
    """
    reg = registry if registry is not None else DEFAULT_REGISTRY

    # 1. Идентификатор
    if not isinstance(profile_id, str) or not profile_id.strip():
        raise ProfileStructureError(
            f"profile_id: непустая строка требуется; получено "
            f"{profile_id!r}")

    # 2. Поиск объявления (fail-closed, БЕЗ fallback — ТЗ §5)
    definition = reg.get(profile_id)
    if definition is None:
        raise UnknownProfileError(
            f"неизвестный profile_id {profile_id!r}; известные: "
            f"{', '.join(reg.known_profile_ids()) or '(реестр пуст)'}; "
            "автоматический fallback на другой профиль ЗАПРЕЩЁН "
            "(ТЗ Stage G §5)")

    # 3. Структурная целостность объявления
    if not isinstance(definition, ProfileDefinition):
        raise ProfileStructureError(
            "объявление в реестре не является ProfileDefinition")

    # 4. Валидация схемы и параметров (полнота/типы/значения)
    validate_profile_parameters(definition.parameters)

    # 5. Совместимость: ПРИНЯТЫЙ конструктор EngineConfig решает.
    #    Снимок fingerprint'ов считается ДО создания снимка.
    try:
        engine_config = _build_engine_config_checked(definition.parameters)
    except ProfileError:
        raise
    except Exception as exc:
        raise ProfileCompatibilityError(
            f"профиль {profile_id!r} несовместим с принятой "
            f"конфигурацией Stage E: {exc}") from exc

    p_hash = profile_hash(definition.profile_id, definition.profile_version,
                          definition.parameters)
    r_hash = resolved_config_hash(definition.parameters)

    # Внутренняя согласованность fingerprint'а (ТЗ §7: без ложной
    # уверенности в применении профиля). Конструкция EngineConfig выше
    # уже успешна; сверяем хеш разрешённого набора с хешем принятой
    # конфигурации.
    if r_hash != engine_config.config_sha256():
        raise ProfileCompatibilityError(
            "resolved_config_hash не совпал с config_sha256() "
            "EngineConfig: fingerprint канонизации повреждён "
            f"({r_hash[:12]}… != {engine_config.config_sha256()[:12]}…)")

    if activated_at_utc is None:
        activated_at_utc = datetime.datetime.now(
            datetime.timezone.utc).isoformat()

    return ResolvedProfile(
        profile_id=definition.profile_id,
        profile_version=definition.profile_version,
        profile_hash=p_hash,
        resolved_config_hash=r_hash,
        activated_at_utc=activated_at_utc,
        parameters=dict(definition.parameters),
    )


def _build_engine_config_checked(parameters: Mapping[str, Any]):
    """Построение EngineConfig принятым конструктором (совместимость)."""
    from historical_engine.models import EngineConfig
    return EngineConfig(
        figi=parameters["figi"],
        ticker=parameters["ticker"],
        initial_cash=parameters["initial_cash"],
        commission_rate=parameters["commission_rate"],
        slippage_rate=parameters["slippage_rate"],
        stop_loss_fraction=parameters["stop_loss_fraction"],
        take_profit_fraction=parameters["take_profit_fraction"],
        lot_size=parameters["lot_size"],
        contract_multiplier=parameters["contract_multiplier"],
        risk_per_trade_fraction=parameters["risk_per_trade_fraction"],
        max_position_notional_fraction=parameters[
            "max_position_notional_fraction"],
        expected_candle_interval_seconds=parameters[
            "expected_candle_interval_seconds"],
        gap_policy=parameters["gap_policy"],
        calendar=None,
    )


def resolve_active_profile(
        registry: Optional[ProfileRegistry] = None,
        *,
        activated_at_utc: Optional[str] = None,
) -> ResolvedProfile:
    """Разрешить АКТИВНЫЙ профиль (ACTIVE_STRATEGY_PROFILE, ТЗ §5).

    Вызывается при безопасном старте (до начала торгового цикла).
    Неизвестный/повреждённый активный профиль — отказ запуска;
    fallback отсутствует (проверено тестом «нет скрытых fallback»).
    """
    return resolve_profile(ACTIVE_STRATEGY_PROFILE, registry,
                           activated_at_utc=activated_at_utc)

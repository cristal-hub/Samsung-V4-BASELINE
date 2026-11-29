# strategy_profiles/__init__.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.
# STRATEGY PROFILES — механизм переключения профилей стратегии.
#
# НАЗНАЧЕНИЕ (ТЗ Stage G §4): единый механизм выбора заранее
# определённых наборов СУЩЕСТВУЮЩИХ параметров Exit / Risk / Execution
# (+ обязательный run-setup контекста прогона) БЕЗ изменения торговой
# логики и контрактов Stage A–F. Это ПЕРЕКЛЮЧАТЕЛЬ конфигураций,
# а не новая стратегия (ТЗ §8, §11).
#
# ПУБЛИЧНЫЙ ИНТЕРФЕЙС:
#   ACTIVE_STRATEGY_PROFILE          — единый идентификатор активного
#                                      профиля (resolver, ТЗ §5);
#                                      смена + перезапуск = безопасное
#                                      переключение (ТЗ §6);
#   resolve_profile(id)              — атомарное разрешение профиля
#                                      в неизменяемый ResolvedProfile
#                                      с SHA-256 fingerprint'ами;
#   resolve_active_profile()         — разрешение активного профиля
#                                      при безопасном старте;
#   ResolvedProfile                  — снимок: to_engine_config()
#                                      (принятая EngineConfig),
#                                      identity_block() (§7);
#   ProfileRegistry / register_profile — реестр (§4.1);
#   ProfileDefinition                — объявление профиля;
#   BASELINE_PROFILE                 — встроенный baseline-профиль
#                                      (точные принятые значения, §8);
#   ошибки (ProfileError*)           — fail-closed иерархия (§5).
#
# ГАРАНТИИ (проверяются тестами Stage G):
#   * никаких частично загруженных настроек (атомарность, §5);
#   * никакого fallback на другой профиль (§5);
#   * никакого чтения окружения/сети (§1, §9);
#   * fingerprint детерминирован и стабилен (§9.8–9.10);
#   * паритет BASELINE с исходной конфигурацией (§10).
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS.

from .manifest import (
    canonical_json,
    profile_hash,
    resolved_config_hash,
)
from .models import (
    ALL_PARAMETER_KEYS,
    ProfileCompatibilityError,
    ProfileDefinition,
    ProfileError,
    ProfileStructureError,
    ProfileValidationError,
    RegistryIntegrityError,
    ResolvedProfile,
    RUN_PARAMETER_KEYS,
    SCHEMA_VERSION,
    STRATEGY_PARAMETER_KEYS,
    UnknownProfileError,
)
from .registry import (
    BASELINE_PROFILE,
    BASELINE_PROFILE_ID,
    BASELINE_PROFILE_VERSION,
    DEFAULT_REGISTRY,
    ProfileRegistry,
)
from .resolver import (
    ACTIVE_STRATEGY_PROFILE,
    resolve_active_profile,
    resolve_profile,
)
from .validation import validate_profile_parameters, validate_schema_version

__all__ = [
    "ALL_PARAMETER_KEYS",
    "ACTIVE_STRATEGY_PROFILE",
    "BASELINE_PROFILE",
    "BASELINE_PROFILE_ID",
    "BASELINE_PROFILE_VERSION",
    "DEFAULT_REGISTRY",
    "ProfileCompatibilityError",
    "ProfileDefinition",
    "ProfileError",
    "ProfileRegistry",
    "ProfileStructureError",
    "ProfileValidationError",
    "RegistryIntegrityError",
    "ResolvedProfile",
    "RUN_PARAMETER_KEYS",
    "SCHEMA_VERSION",
    "STRATEGY_PARAMETER_KEYS",
    "UnknownProfileError",
    "canonical_json",
    "profile_hash",
    "register_profile",
    "resolve_active_profile",
    "resolve_profile",
    "resolved_config_hash",
    "validate_profile_parameters",
    "validate_schema_version",
]


def register_profile(definition: ProfileDefinition,
                     registry: ProfileRegistry = None) -> None:
    """Зарегистрировать профиль в реестре (по умолчанию — дефолтном).

    Явная функция реестра (ТЗ §4.1). Дубликат id — ошибка. Валидация
    значений выполняется на разрешении (fail-closed), а не здесь.
    """
    if registry is None:
        registry = DEFAULT_REGISTRY
    registry.register(definition)

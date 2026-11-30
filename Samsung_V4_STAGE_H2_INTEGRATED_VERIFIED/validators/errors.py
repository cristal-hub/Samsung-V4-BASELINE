# validators/errors.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# USER STRATEGY DEFINITIONS, PARAMETER PROFILES & BLOCK REGISTRY.
#
# Единая иерархия ошибок Stage H.2 (fail-closed).
#
# ПРИНЦИП (ТЗ H.2 §2, §4, §5):
#   * любое нарушение структуры, ссылок, версий или целостности —
#     контролируемая ошибка соответствующего слоя;
#   * НИКАКИХ скрытых подстановок значений, умолчаний «на всякий случай»
#     и молчаливого игнорирования неизвестных полей;
#   * частично валидный артефакт не существует: объект не создаётся.
#
# STRATEGY LOGIC: UNCHANGED. OFFLINE ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. NO OPTIMIZATION. NO принудительных сделок (механизм не
# переносится в новую архитектуру, ТЗ раздела 2).

from __future__ import annotations


class H2Error(Exception):
    """Базовая ошибка Stage H.2 (fail-closed)."""


class DefinitionError(H2Error):
    """Ошибка определения стратегии (strategy_definitions)."""


class ProfileError(H2Error):
    """Ошибка профиля параметров (parameter_profiles)."""


class RegistryError(H2Error):
    """Ошибка реестра блоков (block_registry)."""


class PassportError(H2Error):
    """Ошибка Strategy Passport (strategy_passports)."""


class PassportMismatchError(PassportError):
    """Паспорт не соответствует исходному Definition/реестру.

    Fail-closed (ТЗ H.2 §7): несовпадение паспорта с Definition — отказ,
    никакой «автоматической починки» паспорта не существует.
    """


class SelectionError(H2Error):
    """Ошибка назначения активного профиля (active_selection)."""


class NoActiveSelectionError(SelectionError):
    """Корректное назначение отсутствует.

    ТЗ H.2 §8 правило 7: отсутствие назначения НЕ приводит к выбору
    случайного профиля — возвращается явная ошибка.
    """


class BridgeError(H2Error):
    """Ошибка моста к публичному API Stage A (compat.stage_a_bridge).

    Возникает, когда принятый strategy_api.py не найден, найден с
    НЕОЖИДАННЫМ SHA-256 (изменение принятого файла) или его публичный
    API не соответствует зафиксированному контракту. Fail-closed:
    никакого fallback на вторую систему валидации не существует.
    """


class PersistenceError(H2Error):
    """Ошибка целостности/записи документов (validators.persistence)."""

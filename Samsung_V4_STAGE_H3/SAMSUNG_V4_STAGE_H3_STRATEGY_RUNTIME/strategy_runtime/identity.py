# strategy_runtime/identity.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# STRATEGY RUNTIME — идентичность Runtime Instance.
#
# РАЗДЕЛЕНИЕ СУЩНОСТЕЙ (ТЗ H.3 §3): Runtime Instance — конкретный
# экземпляр исполнения стратегии; его ИММУТАБЕЛЬНАЯ идентичность:
#   runtime_instance_id, strategy_id, strategy_version,
#   definition_hash, profile_id, profile_version, instrument_id,
#   execution_run_id.
# Изменяемые атрибуты экземпляра (lifecycle_status, state_version)
# В identity не входят — они принадлежат жизненному циклу и состоянию
# и меняются контролируемыми переходами.
#
# ПРАВИЛА ИДЕНТИФИКАТОРОВ (единые с принятым слоем H.2, validators.ids):
#   * runtime_instance_id / instrument_id / execution_run_id —
#     snake_case ^[a-z][a-z0-9_]{2,63}$ (тот же паттерн ID_PATTERN);
#   * strategy_version / profile_version — строгая SemVer;
#   * definition_hash — hex-digest SHA-256 (64 символа).
#
# ГЕНЕРАЦИЯ runtime_instance_id (ТЗ H.3 §9): если идентификаторы
# генерируются случайно, они НЕ влияют на результат стратегического
# вычисления — state payload экземпляра не содержит
# runtime_instance_id. По умолчанию используется uuid4; для
# воспроизводимой идентификации в тестах предусмотрен детерминированный
# SequentialIdGenerator (программная инъекция, никакого чтения
# окружения).
#
# БЕЗОПАСНОСТЬ: только stdlib; никаких сетевых/файловых/брокерских
# операций; окружение не читается.

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Callable, Mapping, Any

from validators.ids import ID_PATTERN, SEMVER_PATTERN

from .errors import InvalidRuntimeIdentity

# hex-digest SHA-256.
HEX64_PATTERN = re.compile(r"^[0-9a-f]{64}$")

# Префикс генерируемых идентификаторов экземпляров.
DEFAULT_INSTANCE_ID_PREFIX = "rti_"


def validate_runtime_instance_id(value: object) -> str:
    """Непустой snake_case идентификатор экземпляра (паттерн H.2)."""
    if not isinstance(value, str) or not ID_PATTERN.match(value):
        raise InvalidRuntimeIdentity(
            "runtime_instance_id: ожидается snake_case идентификатор "
            "^[a-z][a-z0-9_]{2,63}$; получено "
            f"{value!r}")
    return value


def validate_instrument_id(value: object) -> str:
    if not isinstance(value, str) or not ID_PATTERN.match(value):
        raise InvalidRuntimeIdentity(
            f"instrument_id: ожидается snake_case идентификатор; "
            f"получено {value!r}")
    return value


def validate_execution_run_id(value: object) -> str:
    if not isinstance(value, str) or not ID_PATTERN.match(value):
        raise InvalidRuntimeIdentity(
            f"execution_run_id: ожидается snake_case идентификатор; "
            f"получено {value!r}")
    return value


def validate_strategy_version(value: object, field: str) -> str:
    if not isinstance(value, str) or not SEMVER_PATTERN.match(value):
        raise InvalidRuntimeIdentity(
            f"{field}: ожидается строгая SemVer-версия "
            f"'MAJOR.MINOR.PATCH'; получено {value!r}")
    return value


def validate_definition_hash(value: object) -> str:
    if not isinstance(value, str) or not HEX64_PATTERN.match(value):
        raise InvalidRuntimeIdentity(
            "definition_hash: ожидается SHA-256 hexdigest (64 hex-"
            f"символа); получено {value!r}")
    return value


@dataclass(frozen=True)
class RuntimeInstanceIdentity:
    """Иммутабельная идентичность экземпляра Runtime (ТЗ H.3 §3.4).

    Поля lifecycle_status и state_version (ТЗ §3.4) сознательно НЕ
    входят: они изменяемы и принадлежат жизненному циклу/состоянию
    экземпляра; identity описывает КТО исполняется, ГДЕ и НА ЧЁМ.
    """

    runtime_instance_id: str
    strategy_id: str
    strategy_version: str
    definition_hash: str
    profile_id: str
    profile_version: str
    instrument_id: str
    execution_run_id: str

    def __post_init__(self) -> None:
        validate_runtime_instance_id(self.runtime_instance_id)
        if not isinstance(self.strategy_id, str) or \
                not ID_PATTERN.match(self.strategy_id):
            raise InvalidRuntimeIdentity(
                f"strategy_id: ожидается snake_case идентификатор; "
                f"получено {self.strategy_id!r}")
        validate_strategy_version(self.strategy_version, "strategy_version")
        validate_definition_hash(self.definition_hash)
        if not isinstance(self.profile_id, str) or \
                not ID_PATTERN.match(self.profile_id):
            raise InvalidRuntimeIdentity(
                f"profile_id: ожидается snake_case идентификатор; "
                f"получено {self.profile_id!r}")
        validate_strategy_version(self.profile_version, "profile_version")
        validate_instrument_id(self.instrument_id)
        validate_execution_run_id(self.execution_run_id)

    def as_dict(self) -> "dict[str, str]":
        """JSON-совместимая копия identity (для snapshot-конверта)."""
        return {
            "runtime_instance_id": self.runtime_instance_id,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "definition_hash": self.definition_hash,
            "profile_id": self.profile_id,
            "profile_version": self.profile_version,
            "instrument_id": self.instrument_id,
            "execution_run_id": self.execution_run_id,
        }

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> \
            "RuntimeInstanceIdentity":
        """Строгая сборка identity из отображения (fail-closed)."""
        if not isinstance(mapping, Mapping):
            raise InvalidRuntimeIdentity(
                "identity: ожидается отображение; получено "
                f"{type(mapping).__name__}")
        required = ("runtime_instance_id", "strategy_id",
                    "strategy_version", "definition_hash", "profile_id",
                    "profile_version", "instrument_id", "execution_run_id")
        for key in required:
            if key not in mapping:
                raise InvalidRuntimeIdentity(
                    f"identity: отсутствует обязательное поле '{key}'")
        unknown = sorted(set(mapping.keys()) - set(required))
        if unknown:
            raise InvalidRuntimeIdentity(
                "identity: неизвестные ключи (fail-closed): "
                + ", ".join(unknown))
        return cls(
            runtime_instance_id=mapping["runtime_instance_id"],
            strategy_id=mapping["strategy_id"],
            strategy_version=mapping["strategy_version"],
            definition_hash=mapping["definition_hash"],
            profile_id=mapping["profile_id"],
            profile_version=mapping["profile_version"],
            instrument_id=mapping["instrument_id"],
            execution_run_id=mapping["execution_run_id"],
        )


def make_uuid_runtime_instance_id() -> str:
    """Генератор по умолчанию: случайный, уникальный, snake_case.

    Случайность затрагивает ТОЛЬКО идентификацию экземпляра и не
    влияет на стратегическое вычисление (state payload не содержит
    runtime_instance_id — проверено тестами детерминизма H.3).
    """
    return DEFAULT_INSTANCE_ID_PREFIX + uuid.uuid4().hex[:24]


class SequentialIdGenerator:
    """Детерминированный генератор идентификаторов для тестов/replay.

    Воспроизводимая идентификация (ТЗ H.3 §9): одинаковая
    последовательность вызовов даёт одинаковые идентификаторы
    ('rti_0001', 'rti_0002', ...). Никакого чтения времени/окружения.
    """

    def __init__(self, prefix: str = DEFAULT_INSTANCE_ID_PREFIX) -> None:
        if not isinstance(prefix, str) or not prefix or \
                any(ch not in "abcdefghijklmnopqrstuvwxyz0123456789_"
                    for ch in prefix) or not prefix[0].isalpha():
            raise InvalidRuntimeIdentity(
                f"prefix: ожидается строчный буквенный префикс; "
                f"получено {prefix!r}")
        self._prefix = prefix
        self._counter = 0

    def __call__(self) -> str:
        self._counter += 1
        candidate = f"{self._prefix}{self._counter:04d}"
        validate_runtime_instance_id(candidate)
        return candidate


IdGenerator = Callable[[], str]

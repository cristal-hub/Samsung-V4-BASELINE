# strategy_runtime/manager.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# STRATEGY RUNTIME — Runtime Manager: реестр независимых экземпляров.
#
# ОБЯЗАННОСТИ (ТЗ H.3 §11):
#   * создание экземпляра С ПОЛНОЙ проверкой совместимости:
#       - Strategy Passport сверяется с Definition и реестром
#         спецификаций принятым контрактом H.2 (verify_passport,
#         fail-closed) — PassportValidationError;
#       - Parameter Profile валидируется против Definition и реестра
#         принятым контрактом H.2 (validate_profile; нормализация
#         значений — публичный API Stage A) — DefinitionProfileMismatch;
#       - каждый блок Definition обязан иметь исполнительную
#         реализацию — UnsupportedBlock (SPECIFIED ONLY не исполняются);
#   * предотвращение конфликтов идентификаторов:
#       - runtime_instance_id уникален среди зарегистрированных
#         экземпляров;
#       - ключ (execution_run_id, instrument_id, definition_hash,
#         profile_hash) уникален: один и тот же Definition+Profile на
#         SBER/RunA, SBER/RunB, GAZP/RunA, GAZP/RunB — ЧЕТЫРЕ
#         независимых экземпляра; повторное создание того же
#         сочетания — InvalidRuntimeIdentity;
#   * поиск: по runtime_instance_id; по (execution_run_id,
#     instrument_id) — все подходящие экземпляры;
#   * независимое завершение/удаление и изолированный reset.
#
# ВАЖНО: Manager НЕ содержит торговой логики и НЕ содержит общего
# изменяемого состояния стратегий — он управляет экземплярами
# (mapping runtime_instance_id -> RuntimeInstance), всё изменяемое
# состояние исполнения живёт ВНУТРИ экземпляров.
#
# БЕЗОПАСНОСТЬ: только stdlib; никаких сетевых/файловых/брокерских
# операций; окружение не читается.

from __future__ import annotations

from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from block_registry.registry import BlockRegistry
from parameter_profiles.model import ParameterProfile
from parameter_profiles.validate import validate_profile
from strategy_definitions.model import DefinitionDocument
from strategy_passports.builder import StrategyPassport
from strategy_passports.verify import PassportMismatchError, verify_passport
from validators.errors import ProfileError

from .blocks import ExecutiveBlockRegistry
from .errors import (
    DefinitionProfileMismatch,
    InvalidLifecycleTransition,
    InvalidRuntimeIdentity,
    PassportValidationError,
    UnsupportedBlock,
)
from .events import RuntimeEvent
from .identity import (
    IdGenerator,
    RuntimeInstanceIdentity,
    make_uuid_runtime_instance_id,
    validate_execution_run_id,
    validate_instrument_id,
    validate_runtime_instance_id,
)
from .instance import EventProcessingResult, RuntimeInstance
from .lifecycle import LifecycleStatus


class RuntimeManager:
    """Менеджер независимых Runtime Instance (без торговой логики)."""

    def __init__(self, *,
                 id_generator: Optional[IdGenerator] = None) -> None:
        self._id_generator: IdGenerator = id_generator or \
            make_uuid_runtime_instance_id
        self._instances: "Dict[str, RuntimeInstance]" = {}
        self._identity_keys: "Dict[Tuple[str, str, str, str], str]" = {}

    # --- создание -------------------------------------------------------------

    def create_instance(self, *, definition: DefinitionDocument,
                        profile: ParameterProfile,
                        passport: StrategyPassport,
                        specification_registry: BlockRegistry,
                        executive_registry: ExecutiveBlockRegistry,
                        instrument_id: str,
                        execution_run_id: str,
                        runtime_instance_id: Optional[str] = None) \
            -> RuntimeInstance:
        """Создание экземпляра с полной проверкой совместимости.

        Порядок проверок (fail-closed, до регистрации):
          1. типы артефактов и идентификаторов;
          2. паспорт: сверка с Definition/реестром (H.2 verify_passport)
             и совпадение identity-полей паспорта с definition;
          3. профиль: совпадение strategy_id/strategy_version и полная
             валидация (H.2 validate_profile);
          4. исполнимость: у каждого блока definition есть совместимая
             исполнительная реализация;
          5. identity: валидность и уникальность.
        """
        if not isinstance(definition, DefinitionDocument):
            raise InvalidRuntimeIdentity(
                "definition: ожидается DefinitionDocument (контракт H.2); "
                f"получено {type(definition).__name__}")
        if not isinstance(profile, ParameterProfile):
            raise InvalidRuntimeIdentity(
                "profile: ожидается ParameterProfile (контракт H.2); "
                f"получено {type(profile).__name__}")
        if not isinstance(passport, StrategyPassport):
            raise PassportValidationError(
                "passport: ожидается StrategyPassport (контракт H.2); "
                f"получено {type(passport).__name__}")
        if not isinstance(specification_registry, BlockRegistry):
            raise InvalidRuntimeIdentity(
                "specification_registry: ожидается BlockRegistry "
                f"(контракт H.2); получено "
                f"{type(specification_registry).__name__}")
        if not isinstance(executive_registry, ExecutiveBlockRegistry):
            raise InvalidRuntimeIdentity(
                "executive_registry: ожидается ExecutiveBlockRegistry "
                f"(контракт H.3); получено "
                f"{type(executive_registry).__name__}")
        validate_instrument_id(instrument_id)
        validate_execution_run_id(execution_run_id)

        # 2. Паспорт (ТЗ H.3 §3.3): сверка паспорта с исходным
        #    Definition обязательна; несовпадение — отказ.
        passport_payload = passport.as_dict()
        if passport_payload["strategy_id"] != definition.strategy_id or \
                passport_payload["strategy_version"] != \
                definition.strategy_version:
            raise PassportValidationError(
                "passport: strategy_id/strategy_version паспорта "
                f"({passport_payload['strategy_id']!r}:"
                f"{passport_payload['strategy_version']!r}) не "
                f"соответствуют definition "
                f"({definition.strategy_id!r}:"
                f"{definition.strategy_version!r})")
        if passport_payload["definition_sha256"] != \
                definition.definition_sha256():
            raise PassportValidationError(
                "passport: definition_sha256 паспорта не совпадает с "
                "фактическим definition_hash (проверка принятого "
                "контракта H.3 §3.3)")
        try:
            verify_passport(passport, definition, specification_registry)
        except PassportMismatchError as exc:
            raise PassportValidationError(
                f"passport: сверка паспорта с Definition/реестром "
                f"не пройдена: {exc}") from exc

        # 3. Профиль (ТЗ H.3 §3.2): профиль не изменяет Definition;
        #    несовпадение версии — отказ.
        if profile.strategy_id != definition.strategy_id or \
                profile.strategy_version != definition.strategy_version:
            raise DefinitionProfileMismatch(
                f"profile {profile.profile_id!r}: привязка "
                f"{profile.strategy_id!r}:{profile.strategy_version!r} "
                f"не соответствует definition "
                f"{definition.strategy_id!r}:"
                f"{definition.strategy_version!r} (автоматическое "
                "применение профиля другой версии запрещено)")
        try:
            validated = validate_profile(profile, definition,
                                         specification_registry)
        except ProfileError as exc:
            raise DefinitionProfileMismatch(
                f"profile {profile.profile_id!r}: валидация против "
                f"definition/реестра не пройдена: {exc}") from exc

        # 4. Исполнимость блоков (ТЗ H.3 §8): ни один блок definition
        #    не исполняется без зарегистрированной реализации.
        for block in definition.blocks:
            executive_registry.require(block.block_id, block.block_version)

        # 5. Identity (ТЗ H.3 §3.4/§11).
        if runtime_instance_id is None:
            runtime_instance_id = self._id_generator()
        validate_runtime_instance_id(runtime_instance_id)
        if runtime_instance_id in self._instances:
            raise InvalidRuntimeIdentity(
                f"runtime_instance_id {runtime_instance_id!r} уже "
                "используется (конфликт идентификаторов запрещён)")
        identity = RuntimeInstanceIdentity(
            runtime_instance_id=runtime_instance_id,
            strategy_id=definition.strategy_id,
            strategy_version=definition.strategy_version,
            definition_hash=definition.definition_sha256(),
            profile_id=profile.profile_id,
            profile_version=profile.profile_version,
            instrument_id=instrument_id,
            execution_run_id=execution_run_id,
        )
        identity_key = (execution_run_id, instrument_id,
                        identity.definition_hash, validated.profile_hash)
        if identity_key in self._identity_keys:
            raise InvalidRuntimeIdentity(
                f"конфликт идентичности: сочетание (execution_run_id="
                f"{execution_run_id!r}, instrument_id={instrument_id!r}, "
                f"definition_hash={identity.definition_hash[:12]}..., "
                f"profile_hash={validated.profile_hash[:12]}...) уже "
                "зарегистрировано экземпляром "
                f"{self._identity_keys[identity_key]!r} (повторное "
                "создание идентичного сочетания запрещено: используйте "
                "другой execution_run_id или завершите/удалите прежний "
                "экземпляр)")

        instance = RuntimeInstance(
            identity=identity,
            definition=definition,
            validated_profile=validated,
            passport=passport,
            executive_registry=executive_registry,
        )
        self._instances[runtime_instance_id] = instance
        self._identity_keys[identity_key] = runtime_instance_id
        return instance

    # --- поиск ---------------------------------------------------------------

    def get(self, runtime_instance_id: str) -> Optional[RuntimeInstance]:
        return self._instances.get(runtime_instance_id)

    def require(self, runtime_instance_id: str) -> RuntimeInstance:
        instance = self._instances.get(runtime_instance_id)
        if instance is None:
            raise InvalidRuntimeIdentity(
                f"runtime_instance_id {runtime_instance_id!r} не "
                "зарегистрирован (fail-closed: работа с неизвестным "
                "экземпляром невозможна)")
        return instance

    def find(self, *, execution_run_id: str, instrument_id: str) \
            -> Tuple[RuntimeInstance, ...]:
        """Поиск по (execution_run_id, instrument_id).

        Возвращает ВСЕ подходящие экземпляры (разные Definition/Profile
        на одном сочетании прогона и инструмента допустимы — они
        различаются identity-ключом).
        """
        validate_execution_run_id(execution_run_id)
        validate_instrument_id(instrument_id)
        return tuple(sorted(
            (instance for instance in self._instances.values()
             if instance.execution_run_id == execution_run_id
             and instance.instrument_id == instrument_id),
            key=lambda item: item.runtime_instance_id))

    def instances(self) -> Tuple[RuntimeInstance, ...]:
        return tuple(sorted(self._instances.values(),
                            key=lambda item: item.runtime_instance_id))

    def count(self) -> int:
        return len(self._instances)

    # --- операции над экземплярами ----------------------------------------------

    def process_event(self, runtime_instance_id: str,
                      event: RuntimeEvent) -> EventProcessingResult:
        """Делегирование обработки события конкретному экземпляру."""
        return self.require(runtime_instance_id).process_event(event)

    def reset_instance(self, runtime_instance_id: str) -> None:
        """Изолированный reset одного экземпляра (остальные не тронуты)."""
        self.require(runtime_instance_id).reset()

    def terminate(self, runtime_instance_id: str) -> None:
        """Независимое удаление экземпляра из реестра.

        Активные (ACTIVE/PAUSED) экземпляры удалять запрещено: сначала
        требуется complete()/fail()/reset() (явное завершение, никакой
        «тихой» остановки с потерей состояния).
        """
        instance = self.require(runtime_instance_id)
        if instance.lifecycle_status in (LifecycleStatus.ACTIVE,
                                         LifecycleStatus.PAUSED):
            raise InvalidLifecycleTransition(
                f"terminate: экземпляр {runtime_instance_id!r} в "
                f"статусе {instance.lifecycle_status.value} — удаление "
                "запрещено; сначала complete(), fail() или reset() "
                "(явное завершение)")
        del self._instances[runtime_instance_id]
        identity = instance.identity
        definition_hash = identity.definition_hash
        profile_hash = instance.profile_hash
        identity_key = (identity.execution_run_id, identity.instrument_id,
                        definition_hash, profile_hash)
        if self._identity_keys.get(identity_key) == runtime_instance_id:
            del self._identity_keys[identity_key]

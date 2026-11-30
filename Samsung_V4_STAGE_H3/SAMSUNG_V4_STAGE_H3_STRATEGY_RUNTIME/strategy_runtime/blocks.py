# strategy_runtime/blocks.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# STRATEGY RUNTIME — исполнительный слой блоков (Executive Block Registry).
#
# РАЗДЕЛЕНИЕ (ТЗ H.3 §8): Block Registry H.2 — реестр СПЕЦИФИКАЦИЙ
# (контрактов) блоков; наличие записи не означает исполняемость. В H.2
# все 31 блок имеют статус SPECIFIED ONLY — это ограничение сохраняется
# без изменений. Настоящий модуль — ОТДЕЛЬНЫЙ реестр исполнительных
# реализаций:
#   * реализация регистрируется ЯВНО под конкретный
#     (block_id, block_version);
#   * при регистрации проверяется совместимость реализации со
#     СПЕЦИФИКАЦИЕЙ: блок обязан существовать в реестре спецификаций,
#     признак stateful обязан совпадать, outputs/params реализации не
#     могут выходить за пределы объявленных спецификацией;
#   * SPECIFIED ONLY (и REGISTERED без fixture/implementation_ref)
#     блоки исполнению не подлежат: регистрация и поиск реализации
#     отклоняются UnsupportedBlock;
#   * отсутствие регистрации реализации — UnsupportedBlock при создании
#     экземпляра: ни один блок definition не исполняется «по умолчанию».
#
# ДОПУСТИМЫЕ ДЛЯ РЕАЛИЗАЦИИ статусы спецификации:
#   * fixture=True (тестовые блоки Runtime с implementation_ref);
#   * IMPLEMENTED / TESTED / ENGINE_SUPPORTED (реальные блоки будущих
#     этапов — H.2 модель требует implementation_ref).
#
# КОНТРАКТ ИСПОЛНИТЕЛЯ (детерминизм, ТЗ H.3 §9):
#   * execute(context) — ЧИСТАЯ функция: без системного времени,
#     случайности, сети, файловых операций и брокерских обращений;
#   * вход: BlockExecutionContext (block_instance, role, params, event,
#     state) — все поля иммутабельны;
#   * выход: BlockExecutionResult(outputs, next_state); outputs —
#     ровно заявленные ключи; next_state — новый блок состояния
#     (обязателен для stateful), состояние НЕ мутирует;
#   * любое отклонение — BlockExecutionError; обновление состояния
#     экземпляра при этом НЕ применяется (транзакционность).
#
# БЕЗОПАСНОСТЬ: только stdlib; никаких сетевых/файловых/брокерских
# операций.

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Tuple

from validators.canonical import validate_json_value

from block_registry.model import BlockStatus
from block_registry.registry import BlockRegistry

from .errors import (
    BlockExecutionError,
    ExecutiveBlockRegistrationError,
    UnsupportedBlock,
)
from .events import RuntimeEvent

from strategy_definitions.model import BlockInstance, BlockRole


@dataclass(frozen=True)
class BlockExecutionContext:
    """Иммутабельный вход одного блока при обработке события."""

    block_instance: BlockInstance
    role: BlockRole
    params: Mapping[str, Any]
    event: RuntimeEvent
    state: Mapping[str, Any]


@dataclass(frozen=True)
class BlockExecutionResult:
    """Нормализованный результат исполнения блока.

    outputs — ровно заявленные реализацией ключи; next_state — новый
    блок состояния (для stateful-блоков обязателен), передаётся
    экземпляру ТОЛЬКО после успешного исполнения ВСЕХ блоков события.
    """

    outputs: Mapping[str, Any]
    next_state: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class BlockExecutor:
    """Исполнительная реализация одного (block_id, block_version).

    execute — детерминированная чистая функция; initial_state —
    фабрика начального состояния (обязательна для stateful).
    """

    block_id: str
    block_version: str
    outputs: Tuple[str, ...]
    param_names: Tuple[str, ...]
    stateful: bool
    execute: Callable[[BlockExecutionContext], BlockExecutionResult]
    initial_state: Optional[Callable[[], Mapping[str, Any]]] = None
    description: str = ""

    def make_initial_state(self) -> Mapping[str, Any]:
        if not self.stateful:
            return {}
        if self.initial_state is None:
            raise ExecutiveBlockRegistrationError(
                f"{self.block_id}:{self.block_version}: stateful "
                "реализация обязана предоставить initial_state")
        state = dict(self.initial_state())
        try:
            validate_json_value(state, "block initial state")
        except Exception as exc:
            raise ExecutiveBlockRegistrationError(
                f"{self.block_id}:{self.block_version}: initial_state "
                f"не является безопасным JSON: {exc}") from exc
        return state


class ExecutiveBlockRegistry:
    """Явный реестр исполнительных реализаций блоков Runtime.

    Реализация без проверенной совместимости со спецификацией не
    регистрируется (fail-closed); SPECIFIED ONLY блоки не получают
    реализаций (ограничение H.2 сохраняется).
    """

    def __init__(self) -> None:
        self._executors: "dict[tuple[str, str], BlockExecutor]" = {}

    def register(self, executor: BlockExecutor, *,
                 specification_registry: BlockRegistry) -> BlockExecutor:
        """Регистрация реализации с проверкой совместимости со спецификацией.

        Отклонения (fail-closed):
          * исполнитель не BlockExecutor — ExecutiveBlockRegistrationError;
          * (block_id, block_version) отсутствует в реестре
            спецификаций — UnsupportedBlock;
          * спецификация SPECIFIED ONLY (или REGISTERED без
            fixture/implementation_ref) — UnsupportedBlock;
          * stateful реализации не совпадает с stateful спецификации,
            outputs/params выходят за объявленные —
            ExecutiveBlockRegistrationError;
          * повторная регистрация того же (block_id, block_version) —
            ExecutiveBlockRegistrationError.
        """
        if not isinstance(executor, BlockExecutor):
            raise ExecutiveBlockRegistrationError(
                "executor: ожидается BlockExecutor; получено "
                f"{type(executor).__name__}")
        registration = specification_registry.get(executor.block_id,
                                                  executor.block_version)
        if registration is None:
            raise UnsupportedBlock(
                f"{executor.block_id}:{executor.block_version}: "
                "реализация без спецификации запрещена: блок/версия "
                "отсутствует в реестре спецификаций (Block Registry "
                "H.2); сначала опишите контракт блока в каталоге")
        if registration.status is BlockStatus.SPECIFIED:
            raise UnsupportedBlock(
                f"{executor.block_id}:{executor.block_version}: блок "
                "имеет статус SPECIFIED ONLY — исполнение запрещено "
                "(ограничение H.2 сохраняется в H.3: наличие блока в "
                "реестре не означает исполняемость)")
        if registration.status is BlockStatus.REGISTERED and \
                not registration.fixture:
            raise UnsupportedBlock(
                f"{executor.block_id}:{executor.block_version}: блок "
                "имеет статус REGISTERED без fixture/implementation_ref "
                "— исполнительная реализация не подтверждена")
        if executor.stateful != registration.stateful:
            raise ExecutiveBlockRegistrationError(
                f"{executor.block_id}:{executor.block_version}: "
                f"несовместимость реализации и спецификации: stateful "
                f"реализации={executor.stateful}, спецификации="
                f"{registration.stateful}")
        spec_outputs = set(registration.outputs)
        unknown_outputs = sorted(set(executor.outputs) - spec_outputs)
        if unknown_outputs:
            raise ExecutiveBlockRegistrationError(
                f"{executor.block_id}:{executor.block_version}: outputs "
                f"реализации {unknown_outputs} не объявлены "
                "спецификацией блока")
        spec_params = {spec["name"] for spec in registration.param_specs}
        unknown_params = sorted(set(executor.param_names) - spec_params)
        if unknown_params:
            raise ExecutiveBlockRegistrationError(
                f"{executor.block_id}:{executor.block_version}: params "
                f"реализации {unknown_params} не объявлены "
                "спецификацией блока")
        key = (executor.block_id, executor.block_version)
        if key in self._executors:
            raise ExecutiveBlockRegistrationError(
                f"{executor.block_id}:{executor.block_version}: "
                "повторная регистрация реализации запрещена (тихая "
                "замена исполнителя не существует)")
        executor.make_initial_state()  # fail-closed: фабрика состояния проверена
        self._executors[key] = executor
        return executor

    def get(self, block_id: str, block_version: str) \
            -> Optional[BlockExecutor]:
        return self._executors.get((block_id, block_version))

    def require(self, block_id: str, block_version: str) -> BlockExecutor:
        executor = self.get(block_id, block_version)
        if executor is None:
            raise UnsupportedBlock(
                f"{block_id}:{block_version}: исполнительная "
                "реализация не зарегистрирована — блок не может быть "
                "исполнен (UnsupportedBlock); SPECIFIED ONLY блоки "
                "исполнению не подлежат, исполнимые реализации "
                "регистрируются явно")
        return executor

    def registered_keys(self) -> Tuple[Tuple[str, str], ...]:
        return tuple(sorted(self._executors.keys()))

    def count(self) -> int:
        return len(self._executors)

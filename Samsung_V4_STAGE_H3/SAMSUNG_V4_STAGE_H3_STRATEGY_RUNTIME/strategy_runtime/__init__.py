# strategy_runtime/__init__.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# STRATEGY RUNTIME — публичный API Stage H.3.
#
# НАЗНАЧЕНИЕ (ТЗ H.3 §1): универсальный механизм исполнения
# стратегических определений с управлением жизненным циклом и
# изолированным состоянием. Один и тот же Runtime обслуживает будущие
# Historical Execution и Virtual/Paper Execution: различаются источники
# событий и внешние адаптеры, а НЕ стратегическая логика (ТЗ H.3 §2).
#
# ГРАНИЦЫ ЭТАПА: инфраструктура исполнения; никакой торговой логики,
# оптимизации параметров, брокерских операций, ордеров и LIVE-исполнения
# в H.3 нет (READ ONLY BASELINE, VIRTUAL EXECUTION ONLY, NO LIVE ORDERS).
#
# Контракты Definition/Profile/Passport/Registry — ПРИНЯТЫЙ слой H.2
# (strategy_definitions, parameter_profiles, strategy_passports,
# block_registry); собственные альтернативные модели не создаются.

from .errors import (
    StrategyRuntimeError,
    InvalidRuntimeIdentity,
    InvalidLifecycleTransition,
    InvalidEvent,
    DuplicateEvent,
    OutOfOrderEvent,
    InstrumentMismatch,
    ExecutionRunMismatch,
    UnsupportedBlock,
    ExecutiveBlockRegistrationError,
    BlockExecutionError,
    StateIntegrityError,
    StateVersionMismatch,
    DefinitionProfileMismatch,
    PassportValidationError,
)
from .identity import (
    RuntimeInstanceIdentity,
    SequentialIdGenerator,
    make_uuid_runtime_instance_id,
)
from .lifecycle import (
    LifecycleStatus,
    LIFECYCLE_TRANSITIONS,
    allowed_operations,
    transition,
)
from .events import (
    RuntimeEventType,
    RuntimeEvent,
    make_event,
)
from .state import (
    RUNTIME_STATE_SCHEMA_VERSION,
    RUNTIME_SNAPSHOT_SCHEMA_VERSION,
    RuntimeState,
)
from .blocks import (
    BlockExecutionContext,
    BlockExecutionResult,
    BlockExecutor,
    ExecutiveBlockRegistry,
)
from .instance import (
    EventProcessingResult,
    RuntimeInstance,
)
from .manager import RuntimeManager
from .persistence import SnapshotStore

__all__ = [
    # errors
    "StrategyRuntimeError",
    "InvalidRuntimeIdentity",
    "InvalidLifecycleTransition",
    "InvalidEvent",
    "DuplicateEvent",
    "OutOfOrderEvent",
    "InstrumentMismatch",
    "ExecutionRunMismatch",
    "UnsupportedBlock",
    "ExecutiveBlockRegistrationError",
    "BlockExecutionError",
    "StateIntegrityError",
    "StateVersionMismatch",
    "DefinitionProfileMismatch",
    "PassportValidationError",
    # identity
    "RuntimeInstanceIdentity",
    "SequentialIdGenerator",
    "make_uuid_runtime_instance_id",
    # lifecycle
    "LifecycleStatus",
    "LIFECYCLE_TRANSITIONS",
    "allowed_operations",
    "transition",
    # events
    "RuntimeEventType",
    "RuntimeEvent",
    "make_event",
    # state
    "RUNTIME_STATE_SCHEMA_VERSION",
    "RUNTIME_SNAPSHOT_SCHEMA_VERSION",
    "RuntimeState",
    # blocks
    "BlockExecutionContext",
    "BlockExecutionResult",
    "BlockExecutor",
    "ExecutiveBlockRegistry",
    # instance / manager / persistence
    "EventProcessingResult",
    "RuntimeInstance",
    "RuntimeManager",
    "SnapshotStore",
]

# SAMSUNG V4 — STAGE H.3 (точечные корректировки H.3.1) — RUNTIME API SPECIFICATION
# Публичный интерфейс Strategy Runtime (фактический код поставки)

Все подписи приведены по исходникам `strategy_runtime/`. Ничего из
перечисленного не выполняет сетевых, файловых (кроме SnapshotStore с
явным каталогом) или брокерских операций.

> [H.3.1] Изменения контракта против исходного H.3 commit `bd6cd3b`:
> RuntimeEvent получил обязательные поля execution_run_id и
> stream_epoch; EventProcessingResult — поле stream_epoch; добавлена
> ошибка ExecutionRunMismatch; restore_snapshot получил строгую
> политику по lifecycle_status snapshot (цель — только INITIALIZED);
> версии форматов состояния/snapshot подняты до v2 (добавлено
> обязательное поле event_stream_epoch); make_event требует
> execution_run_id и stream_epoch.

## 1. Иерархия ошибок (strategy_runtime/errors.py)

Базовый класс: `StrategyRuntimeError(Exception)`.

Обязательный минимум ТЗ H.3 §10 (имена дословно):

| Ошибка | Когда возникает |
|---|---|
| `InvalidRuntimeIdentity` | невалидные/конфликтующие идентификаторы; повтор runtime_instance_id; дубликат ключа (run, instrument, definition_hash, profile_hash); неверные типы артефактов |
| `InvalidLifecycleTransition` | любой переход/операция вне таблицы LIFECYCLE_TRANSITIONS; process_event вне ACTIVE; restore в недопустимом статусе цели или из snapshot недопустимого статуса-источника ([H.3.1] политика §3.5 STATE_AND_LIFECYCLE_SPECIFICATION); terminate ACTIVE/PAUSED; пустой reason у fail() |
| `InvalidEvent` | событие не соответствует контракту: тип, поля (включая [H.3.1] execution_run_id/stream_epoch), payload-схема, OHLC-геометрия, NaN, bool-подмена числа |
| `DuplicateEvent` | event_id уже обработан экземпляром (в текущем потоке) |
| `OutOfOrderEvent` | sequence_number ≠ ожидаемый (пропуск/назад) или event_time меньше предыдущего; [H.3.1] stream_epoch события ≠ текущий поток состояния (устаревший/опережающий поток) |
| `InstrumentMismatch` | событие чужого инструмента |
| `ExecutionRunMismatch` | [H.3.1] событие чужого execution run (не принимается экземпляром другого прогона даже при совпадающем instrument_id) |
| `UnsupportedBlock` | блок/версия без исполнительной реализации; попытка реализации для SPECIFIED ONLY; реализация без спецификации |
| `BlockExecutionError` | ошибка/неконтрактный результат исполнителя; транзакционный отказ без изменения состояния |
| `StateIntegrityError` | повреждённый snapshot; несовпадение identity; неизвестный lifecycle_status конверта; некорректная структура состояния; [H.3.1] отсутствие обязательных полей/состояний stateful-блоков; нарушение согласованности курсора; дубликаты processed_event_ids; некорректные типы/диапазоны |
| `StateVersionMismatch` | несовместимая версия формата состояния (runtime_state schema) |
| `DefinitionProfileMismatch` | профиль не соответствует definition (strategy/version, покрытие параметров, отказ валидации H.2) |
| `PassportValidationError` | паспорт не соответствует definition/реестру (проверка принятого verify_passport H.2) |

Расширения (за обязательным минимумом ТЗ §10, обоснованы):
`ExecutiveBlockRegistrationError` — некорректная регистрация
реализации (дубликат, несоответствие спецификации); [H.3.1]
`ExecutionRunMismatch` — событие чужого execution run (отдельная
ошибка вместо перегрузки InstrumentMismatch: семантика прогона не
совпадает с семантикой инструмента). Оба относятся к
StrategyRuntimeError; обязательный минимум сохранён дословно.

## 2. Идентичность (strategy_runtime/identity.py)

```python
@dataclass(frozen=True)
class RuntimeInstanceIdentity:
    runtime_instance_id: str    # snake_case ^[a-z][a-z0-9_]{2,63}$
    strategy_id: str            # snake_case
    strategy_version: str       # SemVer MAJOR.MINOR.PATCH
    definition_hash: str        # SHA-256 hexdigest (64 hex)
    profile_id: str             # snake_case
    profile_version: str        # SemVer
    instrument_id: str          # snake_case
    execution_run_id: str       # snake_case
    # методы: as_dict() -> dict[str, str]; from_mapping(mapping)
```

`lifecycle_status` и `state_version` (ТЗ §3.4) — атрибуты ЭКЗЕМПЛЯРА
(изменяемые, контролируемые переходами), в identity не входят.

Генераторы:
* `make_uuid_runtime_instance_id()` — по умолчанию (uuid4, префикс
  `rti_`); влияет только на идентификацию;
* `SequentialIdGenerator(prefix="rti_")` — детерминированный
  (`rti_0001`, `rti_0002`, …) для тестов/replay;
* валидаторы: `validate_runtime_instance_id / validate_instrument_id /
  validate_execution_run_id / validate_strategy_version /
  validate_definition_hash`.

## 3. Жизненный цикл (strategy_runtime/lifecycle.py)

```python
class LifecycleStatus(str, enum.Enum):
    CREATED, INITIALIZED, ACTIVE, PAUSED, COMPLETED, FAILED, RESET

LIFECYCLE_TRANSITIONS: {(статус, операция) -> целевой статус}  # 15 переходов
transition(current, operation) -> LifecycleStatus   # или InvalidLifecycleTransition
allowed_operations(current) -> tuple[str, ...]

# [H.3.1] Политика восстановления snapshot:
RESTORE_TARGET_STATUS = LifecycleStatus.INITIALIZED   # допустимая цель
SNAPSHOT_STATUSES_RESTORE_ALLOWED = (INITIALIZED, ACTIVE, PAUSED)
SNAPSHOT_STATUSES_RESTORE_FORBIDDEN = {FAILED: …, COMPLETED: …,
                                       RESET: …, CREATED: …}  # с обоснованиями
```

Операции: initialize, start, pause, resume, complete, fail, reset.
Полная таблица и эффекты на состояние —
STATE_AND_LIFECYCLE_SPECIFICATION.md.

## 4. События (strategy_runtime/events.py)

```python
class RuntimeEventType(str, enum.Enum):
    MARKET_DATA_UPDATE   # payload: {"price": конечное число > 0}
    BAR_CLOSED           # payload: {"bar": {open, high, low, close, volume}}
    SESSION_STARTED      # payload: {} ровно
    SESSION_ENDED        # payload: {} ровно
    RESET_REQUESTED      # payload: {} ровно

@dataclass(frozen=True)
class RuntimeEvent:
    event_id: str               # непустая строка ≤ 128
    event_type: RuntimeEventType
    instrument_id: str          # snake_case
    event_time: str             # ISO-8601 UTC с "Z"
    sequence_number: int        # целое >= 1 (bool запрещён)
    payload: Mapping            # рекурсивно заморожен
    source: str                 # identity ИСТОЧНИКА данных, ≤ 128
    execution_run_id: str       # [H.3.1] snake_case; привязка к execution run
    stream_epoch: int           # [H.3.1] целое >= 1; поток событий
    # методы: as_dict(); from_mapping(mapping) — строгая сборка
```

Payload-схемы: неизвестные ключи запрещены; bar обязан пройти
OHLC-геометрию (high ≥ max(open, close), low ≤ min(open, close),
high ≥ low; цены конечные положительные; объём конечный неотрицательный).
Равные event_time допускаются (тик и бар одного шага); убывающие —
OutOfOrderEvent при обработке.

[H.3.1] Публичные помощники (переиспользуются состоянием):
`validate_price_value(value, where)` и `validate_bar_payload(bar,
where)` — те же правила для last_price/last_bar в snapshot.

Расширяемость: новый тип события = новая запись RuntimeEventType +
запись в _PAYLOAD_SCHEMAS (изменение контракта — явное, fail-closed
для неизвестных типов).

## 5. Блоки (strategy_runtime/blocks.py)

```python
@dataclass(frozen=True)
class BlockExecutionContext:
    block_instance: BlockInstance   # принятый тип H.2
    role: BlockRole                 # принятый тип H.2
    params: Mapping                 # параметры ЭТОГО экземпляра блока
    event: RuntimeEvent
    state: Mapping                  # текущее блоковое состояние (read-only)

@dataclass(frozen=True)
class BlockExecutionResult:
    outputs: Mapping                # ровно заявленные ключи
    next_state: Mapping | None      # обязателен для stateful

@dataclass(frozen=True)
class BlockExecutor:
    block_id: str
    block_version: str
    outputs: tuple[str, ...]
    param_names: tuple[str, ...]
    stateful: bool
    execute: Callable[[BlockExecutionContext], BlockExecutionResult]
    initial_state: Callable[[], Mapping] | None   # обязателен для stateful
    description: str

class ExecutiveBlockRegistry:
    register(executor, *, specification_registry) -> BlockExecutor
    get(block_id, block_version) -> BlockExecutor | None
    require(block_id, block_version) -> BlockExecutor  # или UnsupportedBlock
    registered_keys() -> tuple[(block_id, version), ...]
    count() -> int
```

Правила регистрации: (block_id, block_version) обязан существовать в
реестре спецификаций; статус SPECIFIED (и REGISTERED без fixture) —
UnsupportedBlock; stateful/outputs/params реализации обязаны
соответствовать спецификации; дубликат регистрации запрещён;
initial_state проверяется на JSON-безопасность немедленно.

## 6. Экземпляр (strategy_runtime/instance.py)

```python
class RuntimeInstance:
    # lifecycle
    initialize(); start(); pause(); resume(); complete(); fail(reason); reset()
    # исполнение
    process_event(event: RuntimeEvent) -> EventProcessingResult
    # состояние
    snapshot() -> Mapping          # замороженный конверт со штампом (v2)
    restore_snapshot(envelope) -> int   # возвращает state_version; [H.3.1]
        # цель — только INITIALIZED; snapshot-статусы INITIALIZED/ACTIVE/
        # PAUSED допустимы; FAILED/COMPLETED/RESET/CREATED и неизвестные
        # значения — контролируемый отказ; lifecycle экземпляра НЕ меняется
    state_payload() -> Mapping|None     # read-only canonical payload
    state_sha256() -> str|None          # отпечаток состояния
    execution_trace() -> tuple[Mapping, ...]
        # [финальная корректировка H.3.1] append-only журнал исполнения
        # ВЕСЬ срок жизни объекта: reset()/RESET_REQUESTED ДОБАВЛЯЮТ
        # запись о сбросе В КОНЕЦ (история обработанных событий
        # сохраняется); initialize()/restore журнал не очищают;
        # кортеж и каждая запись глубоко заморожены (deep_freeze) —
        # попытка изменить журнал или запись через возвращённое
        # значение отклоняется TypeError; повторное получение и ранее
        # выданные представления не позволяют изменить внутренний
        # журнал
    # атрибуты-свойства: см. ARCHITECTURE_REPORT §4

@dataclass(frozen=True)
class EventProcessingResult:
    kind: str                    # "event" | "reset"
    event_id: str
    event_type: str
    sequence_number: int
    state_version_after: int
    stream_epoch: int            # [H.3.1] поток обработки (для reset — новый)
    block_outputs: Mapping[str, Mapping]   # по instance_id
```

[H.3.1] Порядок проверок process_event: ACTIVE → RuntimeEvent →
instrument → execution_run → stream_epoch → duplicate → sequence →
time → payload (сборка) → session-семантика → блоки (транзакционно) →
коммит. Полное описание — EVENT_PROCESSING_SPECIFICATION.md §2.

## 7. Менеджер (strategy_runtime/manager.py)

```python
class RuntimeManager:
    __init__(*, id_generator: Callable[[], str] | None = None)
    create_instance(*, definition, profile, passport,
                    specification_registry, executive_registry,
                    instrument_id, execution_run_id,
                    runtime_instance_id=None) -> RuntimeInstance
    get(id) -> RuntimeInstance | None
    require(id) -> RuntimeInstance
    find(*, execution_run_id, instrument_id) -> tuple[RuntimeInstance, ...]
    instances() -> tuple; count() -> int
    process_event(id, event) -> EventProcessingResult
    reset_instance(id) -> None
    terminate(id) -> None      # запрещено для ACTIVE/PAUSED
```

Порядок проверок create_instance (fail-closed, до регистрации):
типы → паспорт (strategy/version/definition_sha256 + verify_passport
H.2) → профиль (strategy/version + validate_profile H.2) →
исполнимость каждого блока → валидность и уникальность identity.

## 8. Персистентность (strategy_runtime/persistence.py)

```python
class SnapshotStore:
    __init__(directory: str)     # каталог обязан существовать
    save(instance) -> str        # write-once, атомарно, canonical JSON
    load(runtime_instance_id) -> Mapping   # строгая валидация конверта
    has(runtime_instance_id) -> bool
```

Файл: `<directory>/<runtime_instance_id>.snapshot.json`. Перезапись
запрещена; повреждённые артефакты отклоняются (StateIntegrityError).

## 9. Пример минимального использования

```python
from strategy_runtime import (
    ExecutiveBlockRegistry, RuntimeManager, SequentialIdGenerator,
    LifecycleStatus, RuntimeEventType, make_event,
)
from runtime_test_blocks import RUNTIME_TEST_EXECUTORS
from strategy_definitions import DefinitionDocument
from parameter_profiles import ParameterProfile
from parameter_profiles.validate import validate_profile
from strategy_passports.builder import build_passport
from block_registry import BlockRegistry, register_initial_catalog, \
    load_catalog_document, load_catalog_into_registry
from runtime_test_blocks import RUNTIME_TEST_EXECUTORS  # noqa

# 1. Реестры (спецификации H.2 + fixture-каталог H.3)
spec_registry = BlockRegistry(allow_fixtures=True)
register_initial_catalog(spec_registry)
load_catalog_into_registry(load_catalog_document(FIXTURE_CATALOG), spec_registry)

# 2. Реализации
exec_registry = ExecutiveBlockRegistry()
for executor in RUNTIME_TEST_EXECUTORS:
    exec_registry.register(executor, specification_registry=spec_registry)

# 3. Принятые артефакты H.2
definition = DefinitionDocument.from_mapping(DEFINITION_MAPPING)
validated = validate_profile(ParameterProfile.from_mapping(PROFILE_MAPPING),
                             definition, spec_registry)
passport = build_passport(definition, spec_registry)

# 4. Экземпляр
manager = RuntimeManager(id_generator=SequentialIdGenerator())
instance = manager.create_instance(
    definition=definition, profile=validated.profile, passport=passport,
    specification_registry=spec_registry, executive_registry=exec_registry,
    instrument_id="sber", execution_run_id="run_a")
instance.initialize()
instance.start()

# 5. События ([H.3.1] execution_run_id и stream_epoch обязательны)
event = make_event(event_id="evt-0001",
                   event_type=RuntimeEventType.MARKET_DATA_UPDATE,
                   instrument_id="sber", event_time="2026-01-02T10:00:00Z",
                   sequence_number=1, payload={"price": 100.0},
                   source="historical_feed_run_a",
                   execution_run_id="run_a", stream_epoch=1)
result = instance.process_event(event)
```

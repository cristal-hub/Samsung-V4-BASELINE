# strategy_runtime/instance.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3 (корректировки H.3.1:
# точечные исправления перед приёмкой + финальная корректировка
# контракта журнала исполнения).
# STRATEGY RUNTIME — Runtime Instance: исполнение одного экземпляра
# стратегии с изолированным состоянием.
#
# ОБЯЗАННОСТИ (ТЗ H.3 §1/§3/§5/§6/§7):
#   * хранит иммутабельную identity и принятые контракты H.2
#     (DefinitionDocument, валидированный ParameterProfile,
#     StrategyPassport) — СОБСТВЕННЫЕ альтернативные модели не
#     создаются;
#   * управляет жизненным циклом строго по таблице переходов;
#   * обрабатывает события детерминированно и ТРАНЗАКЦИОННО: либо все
#     блоки события успешны и состояние переключается на новый
#     объект, либо состояние остаётся ровно прежним;
#   * выдаёт read-only snapshot; восстанавливает состояние только из
#     совместимого и целостного snapshot ДОПУСТИМОГО статуса
#     (политика восстановления H.3.1 — см. lifecycle.py: цель —
#     заранее подготовленный INITIALIZED; допустимы snapshot статусов
#     INITIALIZED/ACTIVE/PAUSED; FAILED/COMPLETED/RESET/CREATED —
#     контролируемый отказ, обход терминальных статусов невозможен;
#     restore НИКОГДА не изменяет lifecycle_status экземпляра);
#   * ведёт append-only журнал исполнения (execution trace):
#     журнал НЕ ОЧИЩАЕТСЯ НИКАКОЙ операцией; сброс (API reset() или
#     RESET_REQUESTED) ДОБАВЛЯЕТ запись о сбросе В КОНЕЦ журнала,
#     история ранее успешно обработанных событий сохраняется
#     (финальная корректировка контракта журнала H.3.1); каждая
#     запись замораживается (deep_freeze), журнал и все выданные
#     наружу представления глубоко неизменяемы.
#
# ПРИВЯЗКА СОБЫТИЙ (корректировки H.3.1):
#   * каждое событие несёт execution_run_id; экземпляр принимает
#     события только СВОЕГО прогона (ExecutionRunMismatch), даже при
#     совпадающем instrument_id;
#   * каждое событие несёт stream_epoch; экземпляр принимает события
#     только ТЕКУЩЕГО потока state.event_stream_epoch (событие
#     устаревшего или опережающего потока — OutOfOrderEvent); после
#     КАЖДОГО сброса (API reset() или RESET_REQUESTED) поток
#     сменяется (epoch+1), курсор последовательности перезапускается
#     с 1 внутри нового потока.
#
# FAIL-CLOSED (ТЗ H.3 §10):
#   * InvalidEvent/DuplicateEvent/OutOfOrderEvent/InstrumentMismatch/
#     ExecutionRunMismatch/BlockExecutionError — событие отклоняется,
#     состояние НЕ меняется, экземпляр остаётся ACTIVE (повторная
#     доставка того же event_id разрешена после устранения причины:
#     событие не помечено обработанным);
#   * StateIntegrityError — экземпляр немедленно переводится в FAILED;
#     продолжение исполнения после нарушения целостности запрещено;
#   * обработка событий допускается ТОЛЬКО в статусе ACTIVE.
#
# БЕЗОПАСНОСТЬ: только stdlib; никаких сетевых/файловых/брокерских
# операций; системное время и случайность внутри исполнения не
# используются (все метки — из контракта события).

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple

from validators.canonical import validate_json_value
from validators.immutability import deep_freeze, jsonable_copy

from parameter_profiles.validate import ValidatedProfile
from strategy_definitions.model import DefinitionDocument
from strategy_passports.builder import StrategyPassport

from .blocks import (
    BlockExecutionContext,
    BlockExecutionResult,
    BlockExecutor,
    ExecutiveBlockRegistry,
)
from .errors import (
    BlockExecutionError,
    DefinitionProfileMismatch,
    DuplicateEvent,
    ExecutionRunMismatch,
    InvalidEvent,
    InvalidLifecycleTransition,
    InstrumentMismatch,
    OutOfOrderEvent,
    StateIntegrityError,
    UnsupportedBlock,
)
from .events import RuntimeEvent, RuntimeEventType, parse_event_time
from .identity import RuntimeInstanceIdentity
from .lifecycle import (
    LifecycleStatus,
    OP_COMPLETE,
    OP_FAIL,
    OP_INITIALIZE,
    OP_PAUSE,
    OP_RESET,
    OP_RESUME,
    OP_START,
    RESTORE_TARGET_STATUS,
    SNAPSHOT_STATUSES_RESTORE_ALLOWED,
    SNAPSHOT_STATUSES_RESTORE_FORBIDDEN,
    transition,
)
from .state import (
    RuntimeState,
    build_snapshot_envelope,
    rebuild_state_from_payload,
    validate_snapshot_envelope,
)


@dataclass(frozen=True)
class EventProcessingResult:
    """Нормализованный итог обработки одного события (иммутабельный).

    stream_epoch — поток, В КОТОРОМ событие обработано (для обычного
    события — текущий поток экземпляра; для RESET_REQUESTED — НОВЫЙ
    поток, начавшийся сбросом).
    """

    kind: str                       # "event" | "reset"
    event_id: str
    event_type: str
    sequence_number: int
    state_version_after: int
    stream_epoch: int
    block_outputs: Mapping[str, Mapping[str, Any]]


class RuntimeInstance:
    """Экземпляр исполнения стратегии (изолированное состояние)."""

    def __init__(self, *, identity: RuntimeInstanceIdentity,
                 definition: DefinitionDocument,
                 validated_profile: ValidatedProfile,
                 passport: StrategyPassport,
                 executive_registry: ExecutiveBlockRegistry) -> None:
        if not isinstance(identity, RuntimeInstanceIdentity):
            raise InvalidLifecycleTransition(
                "identity: ожидается RuntimeInstanceIdentity; получено "
                f"{type(identity).__name__}")
        if not isinstance(definition, DefinitionDocument):
            raise InvalidLifecycleTransition(
                "definition: ожидается DefinitionDocument (контракт H.2); "
                f"получено {type(definition).__name__}")
        if not isinstance(validated_profile, ValidatedProfile):
            raise InvalidLifecycleTransition(
                "profile: ожидается ValidatedProfile (результат "
                f"validate_profile H.2); получено "
                f"{type(validated_profile).__name__}")
        if not isinstance(passport, StrategyPassport):
            raise InvalidLifecycleTransition(
                "passport: ожидается StrategyPassport (контракт H.2); "
                f"получено {type(passport).__name__}")
        if not isinstance(executive_registry, ExecutiveBlockRegistry):
            raise InvalidLifecycleTransition(
                "executive_registry: ожидается ExecutiveBlockRegistry; "
                f"получено {type(executive_registry).__name__}")
        self._identity = identity
        self._definition = definition
        self._validated = validated_profile
        self._passport = passport
        self._executive_registry = executive_registry
        self._status = LifecycleStatus.CREATED
        self._state: Optional[RuntimeState] = None
        self._trace: "Tuple[Mapping[str, Any], ...]" = ()
        self._fail_reason: Optional[str] = None
        self._instance_ids: Tuple[str, ...] = tuple(
            block.instance_id for block in definition.blocks)
        self._stateful_ids: Tuple[str, ...] = ()
        self._executors: "Dict[str, BlockExecutor]" = {}
        self._block_params = self._resolve_block_params()
        # Append-only журнал исполнения: продляется ТОЛЬКО конкатенацией
        # кортежа (см. _append_trace_record); записи заморожены.

    # --- identity / привязки ---------------------------------------------------

    def _resolve_block_params(self) -> "Dict[str, Mapping[str, Any]]":
        """Параметры экземпляров блоков из валидированного профиля.

        Ключи профила вида '<instance_id>.<param>' группируются по
        instance_id; параметры уровня definition (без точки) блокам НЕ
        передаются (они принадлежат логике входа/выхода — Decision
        Engine, будущий этап). Нормализация значений выполнена принятым
        публичным API Stage A (validate_profile H.2).
        """
        result: "Dict[str, Dict[str, Any]]" = {
            instance_id: {} for instance_id in self._instance_ids}
        for union_name, value in \
                dict(self._validated.normalized_params).items():
            if "." not in union_name:
                continue
            prefix, param = union_name.split(".", 1)
            if prefix in result:
                result[prefix][param] = value
        return {
            instance_id: deep_freeze(params)
            for instance_id, params in result.items()
        }

    @property
    def identity(self) -> RuntimeInstanceIdentity:
        return self._identity

    @property
    def runtime_instance_id(self) -> str:
        return self._identity.runtime_instance_id

    @property
    def instrument_id(self) -> str:
        return self._identity.instrument_id

    @property
    def execution_run_id(self) -> str:
        return self._identity.execution_run_id

    @property
    def strategy_id(self) -> str:
        return self._identity.strategy_id

    @property
    def definition_hash(self) -> str:
        return self._identity.definition_hash

    @property
    def profile_hash(self) -> str:
        return self._validated.profile_hash

    @property
    def config_hash(self) -> str:
        return self._validated.config_hash

    @property
    def definition(self) -> DefinitionDocument:
        return self._definition

    @property
    def passport(self) -> StrategyPassport:
        return self._passport

    @property
    def lifecycle_status(self) -> LifecycleStatus:
        return self._status

    @property
    def fail_reason(self) -> Optional[str]:
        return self._fail_reason

    @property
    def state_version(self) -> int:
        return self._state.state_version if self._state is not None else 0

    # --- жизненный цикл ----------------------------------------------------------

    def _require_transition(self, operation: str) -> LifecycleStatus:
        target = transition(self._status, operation)
        return target

    def _resolve_executors(self) -> "Dict[str, BlockExecutor]":
        """Разрешение исполнителей всех блоков definition (fail-closed).

        Каждый блок definition обязан иметь зарегистрированную
        реализацию, совместимую со спецификацией; SPECIFIED ONLY блоки
        отклоняются UnsupportedBlock. Попутно фиксируется набор
        STATEFUL-блоков (обязательные состояния, корректировка H.3.1).
        """
        executors: "Dict[str, BlockExecutor]" = {}
        stateful_ids: "list[str]" = []
        for block in self._definition.blocks:
            executor = self._executive_registry.require(
                block.block_id, block.block_version)
            missing = sorted(set(executor.param_names)
                             - set(self._block_params[block.instance_id]))
            if missing:
                raise DefinitionProfileMismatch(
                    f"блок {block.instance_id!r} "
                    f"({block.block_id}:{block.block_version}): профиль "
                    f"не предоставляет параметры {missing} (привязки "
                    "параметров обязаны покрывать контракт блока)")
            executors[block.instance_id] = executor
            if executor.stateful:
                stateful_ids.append(block.instance_id)
        self._stateful_ids = tuple(stateful_ids)
        return executors

    def initialize(self) -> None:
        """CREATED|RESET -> INITIALIZED: создание свежего состояния.

        Поток событий: CREATED — первый поток (epoch=1); RESET — поток
        сохраняется (он уже увеличен выполненным сбросом; корректировка
        H.3.1).

        Журнал исполнения (финальная корректировка H.3.1) НЕ очищается
        (append-only): в CREATED он пуст по построению (до initialize()
        экземпляр не был ACTIVE и сбросов не выполнялось); в RESET
        журнал СОХРАНЯЕТСЯ вместе с историей ранее успешно обработанных
        событий и записью выполненного сброса.
        """
        previous_status = self._status
        target = self._require_transition(OP_INITIALIZE)
        self._executors = self._resolve_executors()
        initial_states: "Dict[str, Mapping[str, Any]]" = {}
        for block in self._definition.blocks:
            executor = self._executors[block.instance_id]
            if executor.stateful:
                initial_states[block.instance_id] = \
                    executor.make_initial_state()
        if previous_status is LifecycleStatus.RESET:
            new_version = self._state.state_version + 1 \
                if self._state is not None else 1
            new_epoch = self._state.event_stream_epoch \
                if self._state is not None else 1
        else:
            new_version = 1
            new_epoch = 1
        self._state = RuntimeState(
            state_version=new_version,
            event_stream_epoch=new_epoch,
            block_states=initial_states,
        )
        self._state.integrity_check(self._instance_ids, self._stateful_ids)
        # Журнал не очищается (append-only, финальная корректировка
        # H.3.1): из CREATED он пуст по построению; из RESET —
        # сохраняется (история прежнего потока + запись сброса).
        self._status = target

    def start(self) -> None:
        """INITIALIZED -> ACTIVE: разрешение обработки событий."""
        self._status = self._require_transition(OP_START)

    def pause(self) -> None:
        """ACTIVE -> PAUSED: приостановка обработки событий."""
        self._status = self._require_transition(OP_PAUSE)

    def resume(self) -> None:
        """PAUSED -> ACTIVE: продолжение обработки событий."""
        self._status = self._require_transition(OP_RESUME)

    def complete(self) -> None:
        """ACTIVE|PAUSED -> COMPLETED: штатное завершение экземпляра."""
        self._status = self._require_transition(OP_COMPLETE)

    def fail(self, reason: str) -> None:
        """INITIALIZED|ACTIVE|PAUSED -> FAILED: аварийное завершение.

        Состояние СОХРАНЯЕТСЯ для диагностики (не очищается); обработка
        событий становится невозможна до reset().
        """
        if not isinstance(reason, str) or not reason.strip():
            raise InvalidLifecycleTransition(
                "fail: непустая причина обязательна (диагностика "
                "владельца)")
        self._status = self._require_transition(OP_FAIL)
        self._fail_reason = reason

    def reset(self) -> None:
        """* -> RESET: контролируемый сброс накопленного состояния.

        Состояние пересоздаётся ЗАНОВО (накопленное теряется),
        state_version продолжает монотонно (+1). Журнал исполнения
        НЕ очищается (append-only, финальная корректировка H.3.1):
        запись о выполненном сбросе ДОБАВЛЯЕТСЯ В КОНЕЦ журнала,
        история ранее успешно обработанных событий сохраняется
        (аудит операции). Поток событий сменяется (event_stream_epoch
        + 1): события прежнего потока после сброса не принимаются
        (корректировка H.3.1).
        """
        target = self._require_transition(OP_RESET)
        self._executors = self._resolve_executors()
        initial_states: "Dict[str, Mapping[str, Any]]" = {}
        for block in self._definition.blocks:
            executor = self._executors[block.instance_id]
            if executor.stateful:
                initial_states[block.instance_id] = \
                    executor.make_initial_state()
        previous_version = self._state.state_version \
            if self._state is not None else 0
        previous_epoch = self._state.event_stream_epoch \
            if self._state is not None else 1
        self._state = RuntimeState(
            state_version=previous_version + 1,
            event_stream_epoch=previous_epoch + 1,
            block_states=initial_states,
        )
        self._state.integrity_check(self._instance_ids, self._stateful_ids)
        self._append_trace_record({
            "kind": "reset",
            "trigger": "api",
            "state_version_after": self._state.state_version,
            "stream_epoch_after": self._state.event_stream_epoch,
        })
        self._status = target

    # --- обработка событий ---------------------------------------------------------

    def process_event(self, event: RuntimeEvent) -> EventProcessingResult:
        """Детерминированная транзакционная обработка события.

        Допустимо ТОЛЬКО в статусе ACTIVE; событие обязано принадлежать
        инструменту экземпляра, ЕГО ПРОГОНУ (execution_run_id) и
        ТЕКУЩЕМУ потоку событий (stream_epoch), иметь непрерывную
        последовательность внутри потока, немонотонно убывающее время
        и уникальный event_id. Любое отклонение оставляет состояние
        ровно прежним (state, trace, state_version).
        """
        if self._status is not LifecycleStatus.ACTIVE:
            raise InvalidLifecycleTransition(
                f"process_event: обработка событий допускается только "
                f"в статусе ACTIVE; текущий статус "
                f"{self._status.value}")
        if not isinstance(event, RuntimeEvent):
            raise InvalidEvent(
                "event: ожидается RuntimeEvent (контракт H.3 §6); "
                f"получено {type(event).__name__}")
        if event.instrument_id != self._identity.instrument_id:
            raise InstrumentMismatch(
                f"event {event.event_id!r}: instrument_id "
                f"{event.instrument_id!r} не совпадает с инструментом "
                f"экземпляра {self._identity.instrument_id!r} (события "
                "чужого инструмента не обрабатываются)")
        # Привязка события к execution run (корректировка H.3.1):
        # событие одного прогона не принимается экземпляром другого
        # прогона даже при совпадающем instrument_id.
        if event.execution_run_id != self._identity.execution_run_id:
            raise ExecutionRunMismatch(
                f"event {event.event_id!r}: execution_run_id "
                f"{event.execution_run_id!r} не совпадает с прогоном "
                f"экземпляра {self._identity.execution_run_id!r} "
                "(события чужого execution run не обрабатываются даже "
                "при совпадающем instrument_id)")
        state = self._state
        if state is None:
            raise StateIntegrityError(
                "process_event: состояние отсутствует (экземпляр не "
                "инициализирован) — исполнение невозможно")
        # Принадлежность ТЕКУЩЕМУ потоку событий (корректировка H.3.1):
        # событие устаревшего/опережающего потока молча не принимается;
        # неоднозначность «старой» и «новой» последовательности после
        # сброса исключена: событие старого потока отклоняется, даже
        # если его sequence_number совпадает с ожидаемым.
        if event.stream_epoch != state.event_stream_epoch:
            raise OutOfOrderEvent(
                f"event {event.event_id!r}: stream_epoch "
                f"{event.stream_epoch} не совпадает с текущим потоком "
                f"{state.event_stream_epoch} (событие устаревшего или "
                "опережающего потока событий; после сброса поток "
                "сменяется, события прежнего потока не принимаются)")
        if event.event_id in state.processed_event_ids:
            raise DuplicateEvent(
                f"event_id {event.event_id!r} уже был обработан "
                "экземпляром (повторная доставка отклоняется; "
                "политика дубликатов — явный отказ, состояние не "
                "меняется)")
        last_sequence = state.last_event["sequence_number"] \
            if state.last_event is not None else 0
        if event.sequence_number != last_sequence + 1:
            raise OutOfOrderEvent(
                f"event {event.event_id!r}: sequence_number "
                f"{event.sequence_number} нарушает непрерывную "
                f"последовательность (ожидается {last_sequence + 1}; "
                "события задним числом/с пропусками молча не "
                "принимаются)")
        event_time = parse_event_time(event.event_time)
        if state.last_event is not None:
            previous_time = parse_event_time(state.last_event["event_time"])
            if event_time < previous_time:
                raise OutOfOrderEvent(
                    f"event {event.event_id!r}: event_time "
                    f"{event.event_time!r} МЕНЬШЕ времени предыдущего "
                    f"обработанного события "
                    f"{state.last_event['event_time']!r} (временной "
                    "порядок нарушен)")

        if event.event_type is RuntimeEventType.RESET_REQUESTED:
            return self._process_reset_event(event)

        if event.event_type is RuntimeEventType.SESSION_STARTED \
                and state.session_open:
            raise InvalidEvent(
                f"event {event.event_id!r}: SESSION_STARTED при уже "
                "открытой сессии (повторное открытие запрещено)")
        if event.event_type is RuntimeEventType.SESSION_ENDED \
                and not state.session_open:
            raise InvalidEvent(
                f"event {event.event_id!r}: SESSION_ENDED без открытой "
                "сессии (закрытие несуществующей сессии запрещено)")

        block_outputs, block_updates = self._execute_blocks(event)

        session_open = state.session_open
        if event.event_type is RuntimeEventType.SESSION_STARTED:
            session_open = True
        elif event.event_type is RuntimeEventType.SESSION_ENDED:
            session_open = False
        last_price = float(event.payload["price"]) \
            if event.event_type is RuntimeEventType.MARKET_DATA_UPDATE \
            else state.last_price
        last_bar = dict(event.payload["bar"]) \
            if event.event_type is RuntimeEventType.BAR_CLOSED \
            else state.last_bar

        new_state = state.with_committed_event(
            event,
            block_updates=block_updates,
            new_state_version=state.state_version + 1,
            session_open=session_open,
            last_price=last_price,
            last_bar=last_bar,
        )
        try:
            new_state.integrity_check(self._instance_ids, self._stateful_ids)
        except StateIntegrityError:
            # Fail-closed: экземпляр немедленно переводится в FAILED;
            # прежнее состояние не было заменено (ошибка возникла на
            # новом объекте), продолжение исполнения запрещено.
            self._status = transition(self._status, OP_FAIL)
            self._fail_reason = \
                "StateIntegrityError при фиксации обновления состояния"
            raise
        self._state = new_state
        self._append_trace_record({
            "kind": "event",
            "event_id": event.event_id,
            "event_type": event.event_type.value,
            "sequence_number": event.sequence_number,
            "event_time": event.event_time,
            "source": event.source,
            "stream_epoch": state.event_stream_epoch,
            "state_version_after": new_state.state_version,
            "block_outputs": jsonable_copy(dict(block_outputs)),
        })
        return EventProcessingResult(
            kind="event",
            event_id=event.event_id,
            event_type=event.event_type.value,
            sequence_number=event.sequence_number,
            state_version_after=new_state.state_version,
            stream_epoch=new_state.event_stream_epoch,
            block_outputs=deep_freeze(
                {key: dict(value) for key, value in
                 block_outputs.items()}),
        )

    def _process_reset_event(self, event: RuntimeEvent) \
            -> EventProcessingResult:
        """RESET_REQUESTED: контролируемый сброс событием (из ACTIVE).

        СЕМАНТИКА ПОТОКА СОБЫТИЙ (корректировка H.3.1):
          * сам RESET_REQUESTED принадлежит СТАРОМУ потоку (его
            stream_epoch проверен вызывающим кодом и равен текущему);
          * сброс ЗАВЕРШАЕТ старый поток и начинает новый:
            event_stream_epoch + 1;
          * курсор последовательности перезапускается: в новом потоке
            первое событие обязано иметь sequence_number == 1
            (счётчики events_processed/processed_event_ids/last_event
            обнулены вместе с накопленным состоянием);
          * события СТАРОГО потока (в том числе повторная доставка
            того же RESET_REQUESTED) после сброса отклоняются по
            stream_epoch (OutOfOrderEvent) — неоднозначность «старой»
            и «новой» последовательности исключена;
          * экземпляр переходит в статус RESET (явный переход таблицы
            жизненного цикла); продолжение — initialize() + start();
          * журнал исполнения НЕ очищается (append-only, финальная
            корректировка H.3.1): запись о сбросе ДОБАВЛЯЕТСЯ В КОНЕЦ
            журнала, история ранее успешно обработанных событий
            прежнего потока сохраняется.
        """
        state = self._state
        self._executors = self._resolve_executors()
        initial_states: "Dict[str, Mapping[str, Any]]" = {}
        for block in self._definition.blocks:
            executor = self._executors[block.instance_id]
            if executor.stateful:
                initial_states[block.instance_id] = \
                    executor.make_initial_state()
        new_state = state.with_reset(
            new_state_version=state.state_version + 1,
            new_stream_epoch=state.event_stream_epoch + 1,
            block_initial_states=initial_states,
        )
        new_state.integrity_check(self._instance_ids, self._stateful_ids)
        self._state = new_state
        self._status = transition(self._status, OP_RESET)
        self._append_trace_record({
            "kind": "reset",
            "trigger": "event",
            "event_id": event.event_id,
            "sequence_number": event.sequence_number,
            "state_version_after": new_state.state_version,
            "stream_epoch_after": new_state.event_stream_epoch,
        })
        return EventProcessingResult(
            kind="reset",
            event_id=event.event_id,
            event_type=event.event_type.value,
            sequence_number=event.sequence_number,
            state_version_after=new_state.state_version,
            stream_epoch=new_state.event_stream_epoch,
            block_outputs={},
        )

    def _execute_blocks(self, event: RuntimeEvent) \
            -> "Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]":
        """Исполнение ВСЕХ блоков события (транзакционно, без коммита).

        Возвращает (outputs по instance_id, обновления состояния по
        instance_id). Любая ошибка — BlockExecutionError; вызывающий
        код НЕ применяет обновления, состояние остаётся прежним.
        """
        outputs: "Dict[str, Dict[str, Any]]" = {}
        updates: "Dict[str, Dict[str, Any]]" = {}
        for block in self._definition.blocks:
            executor = self._executors[block.instance_id]
            context = BlockExecutionContext(
                block_instance=block,
                role=block.role,
                params=self._block_params[block.instance_id],
                event=event,
                state=self._state.block_states.get(block.instance_id, {})
                if self._state is not None else {},
            )
            try:
                result = executor.execute(context)
            except BlockExecutionError:
                raise
            except Exception as exc:
                raise BlockExecutionError(
                    f"блок {block.instance_id!r} "
                    f"({block.block_id}:{block.block_version}) не был "
                    f"исполнен: {type(exc).__name__}: {exc}") from exc
            if not isinstance(result, BlockExecutionResult):
                raise BlockExecutionError(
                    f"блок {block.instance_id!r}: реализация вернула "
                    f"{type(result).__name__} вместо "
                    "BlockExecutionResult (контракт исполнителя)")
            output_keys = set(dict(result.outputs).keys())
            if output_keys != set(executor.outputs):
                raise BlockExecutionError(
                    f"блок {block.instance_id!r}: outputs реализации "
                    f"{sorted(output_keys)} не совпадают с заявленными "
                    f"{sorted(executor.outputs)} (нормализованный "
                    "результата контракта нарушен)")
            try:
                validate_json_value(dict(result.outputs),
                                    f"block {block.instance_id} outputs")
            except Exception as exc:
                raise BlockExecutionError(
                    f"блок {block.instance_id!r}: outputs не являются "
                    f"безопасным JSON: {exc}") from exc
            if executor.stateful:
                if result.next_state is None or \
                        not isinstance(result.next_state, Mapping):
                    raise BlockExecutionError(
                        f"блок {block.instance_id!r}: stateful "
                        "реализация обязана вернуть next_state")
                try:
                    validate_json_value(dict(result.next_state),
                                        f"block {block.instance_id} state")
                except Exception as exc:
                    raise BlockExecutionError(
                        f"блок {block.instance_id!r}: next_state не "
                        f"является безопасным JSON: {exc}") from exc
                updates[block.instance_id] = dict(result.next_state)
            else:
                if result.next_state is not None:
                    raise BlockExecutionError(
                        f"блок {block.instance_id!r}: stateless "
                        "реализация вернула next_state (состояние "
                        "stateless-блока не существует)")
            outputs[block.instance_id] = jsonable_copy(result.outputs)
        return outputs, updates

    # --- состояние: snapshot / restore / журнал -------------------------------------

    def snapshot(self) -> Mapping[str, Any]:
        """Read-only snapshot (глубоко замороженный конверт со штампом).

        Наружу НЕ отдаётся прямая ссылка на внутреннее состояние:
        snapshot — независимая замороженная копия; изменение результата
        невозможно (TypeError/AttributeError на любой попытке записи).
        """
        if self._state is None:
            raise InvalidLifecycleTransition(
                "snapshot: состояние не создано (экземпляр не "
                "инициализирован)")
        return build_snapshot_envelope(
            self._identity.as_dict(), self._status.value, self._state)

    def restore_snapshot(self, envelope: Mapping[str, Any]) -> int:
        """Восстановление состояния из snapshot (fail-closed, H.3.1).

        ПОЛИТИКА (см. lifecycle.py):
          * цель — ЗАРАНЕЕ ПОДГОТОВЛЕННЫЙ экземпляр: только статус
            INITIALIZED (CREATED -> initialize()); restore в RESET
            отклоняется — единственный выход из RESET это initialize(),
            который пересоздал бы состояние и отбросил восстановленное;
          * допустимы snapshot статусов INITIALIZED/ACTIVE/PAUSED
            (SNAPSHOT_STATUSES_RESTORE_ALLOWED); FAILED/COMPLETED —
            терминальные статусы, восстановление их состояния в другой
            экземпляр позволило бы продолжить исполнение в обход
            терминального решения — контролируемый отказ;
            RESET/CREATED — контролируемый отказ (восстанавливать
            нечего/снимок невозможен);
          * restore НИКОГДА не изменяет lifecycle_status экземпляра
            (никаких неявных переходов): после restore владелец явно
            вызывает start().

        Проверяются: формат конверта и штамп целостности, статус
        жизненного цикла источника (строго), identity экземпляра
        (включая definition_hash и profile identity), версия схемы
        состояния, структура, поля, типы, диапазоны, согласованность
        курсора и обязательные состояния stateful-блоков.
        Возвращает state_version восстановленного состояния.
        """
        if self._status is not RESTORE_TARGET_STATUS:
            if self._status is LifecycleStatus.RESET:
                detail = ("restore_snapshot: экземпляр в статусе RESET — "
                          "единственный выход из RESET это initialize(), "
                          "который пересоздал бы состояние и отбросил "
                          "восстановленное; вызовите initialize() и "
                          "повторите restore")
            else:
                detail = ("restore_snapshot: восстановление допускается "
                          "только в заранее подготовленный экземпляр "
                          f"(статус {RESTORE_TARGET_STATUS.value}); "
                          f"текущий статус {self._status.value}")
            raise InvalidLifecycleTransition(detail)
        identity_payload, snapshot_status, state_payload = \
            validate_snapshot_envelope(envelope)
        if snapshot_status not in {
                status.value
                for status in SNAPSHOT_STATUSES_RESTORE_ALLOWED}:
            reason = SNAPSHOT_STATUSES_RESTORE_FORBIDDEN.get(
                LifecycleStatus(snapshot_status))
            raise InvalidLifecycleTransition(
                f"restore_snapshot: lifecycle_status snapshot "
                f"{snapshot_status!r} не допустим для восстановления — "
                f"{reason}")
        if identity_payload != self._identity.as_dict():
            raise StateIntegrityError(
                "snapshot: identity не совпадает с identity экземпляра "
                "(восстановление чужого/изменённого состояния "
                "запрещено; проверяются runtime_instance_id, "
                "instrument_id, execution_run_id, definition_hash, "
                "profile identity)")
        self._executors = self._resolve_executors()
        state = rebuild_state_from_payload(
            state_payload, self._instance_ids, self._stateful_ids)
        self._state = state
        # Журнал не очищается (append-only, финальная корректировка
        # H.3.1): restore направлен в заранее подготовленный
        # INITIALIZED-экземпляр, журнал которого в штатном потоке
        # подготовки пуст; сохранение (а не замена) записей — часть
        # контракта append-only журнала.
        return state.state_version

    def _append_trace_record(self, record: "Dict[str, Any]") -> None:
        """Добавление ОДНОЙ записи в КОНЕЦ append-only журнала.

        Единственный способ изменения журнала: кортеж продляется
        конкатенацией (self._trace + (запись,)) — предыдущие записи
        физически не могут быть удалены или переписаны, а ранее
        выданные execution_trace() остаются прежними. Запись
        замораживается (deep_freeze) ДО помещения в журнал, поэтому
        внутренний журнал и все возвращаемые представления глубоко
        неизменяемы (финальная корректировка H.3.1: контракт
        execution_trace() — append-only кортеж замороженных записей).
        Все значения записи — безопасный JSON (проверяется при сборке
        записи); не-JSON значение отклоняется deep_freeze
        (fail-closed, ImmutabilityError).
        """
        self._trace = self._trace + (deep_freeze(record),)

    def execution_trace(self) -> "Tuple[Mapping[str, Any], ...]":
        """Append-only журнал исполнения (глубоко неизменяемый).

        [Финальная корректировка H.3.1] Журнал ведётся ВЕСЬ срок жизни
        объекта: сброс (API reset() или RESET_REQUESTED) ДОБАВЛЯЕТ
        запись о сбросе в КОНЕЦ, история ранее успешно обработанных
        событий сохраняется; initialize()/restore_snapshot() журнал не
        очищают. Каждая запись заморожена (deep_freeze: mappingproxy/
        FrozenList/tuple на всех уровнях вложенности) — попытка
        изменить кортеж или любую запись (включая вложенные
        block_outputs) вызывает TypeError/AttributeError. Повторное
        получение журнала и ранее выданные представления никогда не
        позволяют изменить внутренний журнал: записи добавляются
        только конкатенацией нового кортежа.
        """
        return tuple(self._trace)

    def state_payload(self) -> Optional[Mapping[str, Any]]:
        """Read-only canonical payload состояния (для диагностики)."""
        if self._state is None:
            return None
        return deep_freeze(self._state.payload())

    def state_sha256(self) -> Optional[str]:
        """Детерминированный отпечаток состояния (для тестов/replay)."""
        if self._state is None:
            return None
        return self._state.state_sha256()

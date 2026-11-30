# strategy_runtime/state.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3 (точечные корректировки
# перед приёмкой — H.3.1).
# STRATEGY RUNTIME — состояние экземпляра и snapshot-механизм.
#
# ПРИНЦИПЫ (ТЗ H.3 §7):
#   * состояние принадлежит КОНКРЕТНОМУ экземпляру; общего изменяемого
#     состояния у стратегий не существует (никаких глобальных
#     переменных, singleton-объектов и общих словарей);
#   * состояние НЕИЗМЕНЯЕМО по построению (RuntimeState — frozen
#     dataclass): любое обновление возвращает НОВЫЙ объект, поэтому
#     отклонённое событие физически не может оставить частичное
#     изменение (транзакционность гарантируется структурой, а не
#     дисциплиной вызова);
#   * наружу отдаётся ТОЛЬКО read-only snapshot (глубоко замороженная
#     независимая копия); прямой ссылки на внутреннее состояние не
#     существует;
#   * версия состояния (state_version) монотонна: 1 после initialize
#     из CREATED, +1 на каждом зафиксированном обновлении и на reset;
#   * восстановление из snapshot проверяет: версию формата, identity
#     экземпляра, identity Definition/Profile, статус жизненного
#     цикла источника (политика восстановления H.3.1), структуру и
#     целостность (content_sha256); повреждённое или несовместимое
#     состояние отклоняется.
#
# СХЕМА СОСТОЯНИЯ runtime_state_v2 (поля canonical payload):
#   schema_version      — версия схемы ("runtime_state_v2");
#   state_version       — монотонная версия состояния (int >= 1);
#   event_stream_epoch  — номер текущего потока событий (int >= 1;
#                         корректировка H.3.1: +1 при КАЖДОМ сбросе —
#                         API reset() или RESET_REQUESTED; устраняет
#                         неоднозначность «старой» и «новой»
#                         последовательности событий после сброса);
#   events_processed    — число обработанных событий ТЕКУЩЕГО потока
#                         (int >= 0);
#   last_event          — {event_id, event_type, event_time,
#                          sequence_number, source} | None;
#   session_open        — флаг открытой сессии (bool);
#   last_price          — последняя нормализованная цена | None;
#   last_bar            — последняя закрытая свеча (frozen mapping) | None;
#   blocks              — {instance_id: состояние блока (frozen mapping)};
#   processed_event_ids — отсортированный перечень обработанных event_id
#                          ТЕКУЩЕГО потока (контроль повторной доставки).
#
# ИЗМЕНЕНИЕ ФОРМАТА (H.3.1): версия схемы поднята v1 -> v2 (добавлено
# обязательное поле event_stream_epoch и усилены инварианты целостности).
# Автоматической миграции НЕ существует: snapshot формата v1 отклоняется
# (StateVersionMismatch), прецедент ТЗ H.3 §12.
#
# ЦЕЛОСТНОСТЬ (усилена корректировкой H.3.1, fail-closed):
#   * состав block_states совпадает с набором stateful-блоков Definition
#     и зарегистрированных реализаций: отсутствующее состояние любого
#     обязательного stateful-блока отклоняется; неизвестные block states
#     отклоняются; состояние у stateless-блока отклоняется;
#   * строго проверяются обязательные поля snapshot (отсутствие любого —
#     StateIntegrityError, а не KeyError);
#   * согласованность events_processed, processed_event_ids и last_event:
#     events_processed == 0 <=> last_event is None <=> набор
#     processed_event_ids пуст; при events_processed > 0 длина набора
#     равна счётчику, last_event присутствует, его event_id входит в
#     набор, а sequence_number равен events_processed (нумерация потока
#     начинается с 1 и непрерывна);
#   * повторяющиеся processed_event_ids отклоняются ДО преобразования в
#     frozenset;
#   * типы и диапазоны всех полей состояния проверяются строго
#     (bool не является int; цены конечны и положительны; свеча
#     валидируется той же схемой, что и событие BAR_CLOSED);
#   * любое нарушение — контролируемое StateIntegrityError (или
#     StateVersionMismatch для несовместимой версии формата), никогда —
#     случайный KeyError/TypeError.
#
# БЕЗОПАСНОСТЬ: только stdlib; никаких операций ввода-вывода; время
# системы и случайность внутри состояния не используются.

from __future__ import annotations

import types
from dataclasses import dataclass, field, replace
from typing import Any, Dict, FrozenSet, Mapping, Optional, Tuple

from validators.canonical import canonical_sha256, validate_json_value
from validators.errors import PersistenceError
from validators.immutability import deep_freeze, jsonable_copy
from validators.ids import require_iso_utc
from validators.persistence import (
    CONTENT_SHA256_KEY,
    stamp_document,
    verify_document_stamp,
)

from .errors import StateIntegrityError, StateVersionMismatch
from .events import (
    RuntimeEvent,
    RuntimeEventType,
    validate_bar_payload,
    validate_price_value,
)
from .lifecycle import LifecycleStatus

# Версии схем (несовместимые форматы не мигрируют автоматически).
RUNTIME_STATE_SCHEMA_VERSION = "runtime_state_v2"
RUNTIME_SNAPSHOT_SCHEMA_VERSION = "runtime_snapshot_v2"

SNAPSHOT_STAGE_TAG = "H.3"

# Ключи canonical payload состояния (строгая структура snapshot).
STATE_PAYLOAD_KEYS = frozenset({
    "schema_version", "state_version", "event_stream_epoch",
    "events_processed", "last_event", "session_open", "last_price",
    "last_bar", "blocks", "processed_event_ids",
})
LAST_EVENT_KEYS = frozenset({
    "event_id", "event_type", "event_time", "sequence_number", "source",
})

# Допустимые значения event_type в last_event (значения контракта §6).
_EVENT_TYPE_VALUES = frozenset(t.value for t in RuntimeEventType)

# Допустимые значения lifecycle_status в snapshot-конверте.
_LIFECYCLE_STATUS_VALUES = frozenset(s.value for s in LifecycleStatus)


@dataclass(frozen=True)
class RuntimeState:
    """Неизменяемое состояние конкретного Runtime Instance.

    Все обновления — через методы, возвращающие НОВЫЙ объект
    (dataclasses.replace); старый объект остаётся нетронутым. Блоковые
    состояния (blocks) и курсор события хранятся в замороженных
    структурах; наружу отдаются только независимые копии.
    """

    state_version: int
    events_processed: int = 0
    last_event: Optional[Mapping[str, Any]] = None
    session_open: bool = False
    last_price: Optional[float] = None
    last_bar: Optional[Mapping[str, Any]] = None
    block_states: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    processed_event_ids: FrozenSet[str] = field(default_factory=frozenset)
    event_stream_epoch: int = 1

    # --- каноническое представление ------------------------------------------

    def payload(self) -> "dict[str, Any]":
        """Canonical JSON-совместимый payload состояния (без identity).

        runtime_instance_id в payload сознательно НЕ входит: случайно
        сгенерированный идентификатор экземпляра не влияет на
        стратегическое вычисление (ТЗ H.3 §9) — два экземпляра с
        одинаковыми Definition/Profile/событиями имеют ПОБИТОВО
        одинаковый payload состояния. event_stream_epoch входит:
        номер потока детерминирован последовательностью сбросов.
        """
        return {
            "schema_version": RUNTIME_STATE_SCHEMA_VERSION,
            "state_version": self.state_version,
            "event_stream_epoch": self.event_stream_epoch,
            "events_processed": self.events_processed,
            "last_event": jsonable_copy(self.last_event) \
                if self.last_event is not None else None,
            "session_open": self.session_open,
            "last_price": self.last_price,
            "last_bar": jsonable_copy(self.last_bar) \
                if self.last_bar is not None else None,
            "blocks": {
                instance_id: jsonable_copy(block_state)
                for instance_id, block_state in sorted(
                    self.block_states.items())
            },
            "processed_event_ids": sorted(self.processed_event_ids),
        }

    def state_sha256(self) -> str:
        """Детерминированный отпечаток состояния (канонический JSON)."""
        return canonical_sha256(self.payload())

    # --- обновления (всегда новый объект) -------------------------------------

    def with_committed_event(
            self, event: RuntimeEvent, *,
            block_updates: Mapping[str, Mapping[str, Any]],
            new_state_version: int,
            session_open: bool,
            last_price: Optional[float],
            last_bar: Optional[Mapping[str, Any]]) \
            -> "RuntimeState":
        """Зафиксированное обновление после успешного события.

        session_open/last_price/last_bar передаются ЯВНО новыми
        значениями (вызывающий код передаёт прежние значения, если
        событие их не меняет — явность вместо скрытых умолчаний);
        last_event формируется из контракта события. Поток событий
        (event_stream_epoch) сохраняется: событие обрабатывается в
        ТЕКУЩЕМ потоке (принадлежность проверена вызывающим кодом).
        """
        blocks = dict(self.block_states)
        for instance_id, update in block_updates.items():
            blocks[instance_id] = deep_freeze(dict(update))
        last_event = {
            "event_id": event.event_id,
            "event_type": event.event_type.value,
            "event_time": event.event_time,
            "sequence_number": event.sequence_number,
            "source": event.source,
        }
        return replace(
            self,
            state_version=new_state_version,
            events_processed=self.events_processed + 1,
            last_event=deep_freeze(last_event),
            session_open=session_open,
            last_price=last_price,
            last_bar=deep_freeze(dict(last_bar))
            if last_bar is not None else None,
            block_states=types.MappingProxyType(blocks),
            processed_event_ids=self.processed_event_ids
            | frozenset({event.event_id}),
        )

    def with_reset(self, *, new_state_version: int,
                   new_stream_epoch: int,
                   block_initial_states: Mapping[str, Mapping[str, Any]]) \
            -> "RuntimeState":
        """Свежее состояние после reset (накопленное теряется).

        Поток событий сменяется: event_stream_epoch = new_stream_epoch
        (корректировка H.3.1 — предыдущий + 1); курсор последовательности
        перезапускается с 1 ВНУТРИ нового потока.
        """
        return RuntimeState(
            state_version=new_state_version,
            event_stream_epoch=new_stream_epoch,
            events_processed=0,
            last_event=None,
            session_open=False,
            last_price=None,
            last_bar=None,
            block_states=types.MappingProxyType({
                instance_id: deep_freeze(dict(initial))
                for instance_id, initial in block_initial_states.items()
            }),
            processed_event_ids=frozenset(),
        )

    # --- целостность ------------------------------------------------------------

    def integrity_check(self, instance_ids: Tuple[str, ...],
                        stateful_instance_ids: Tuple[str, ...]) -> None:
        """Проверка инвариантов состояния (fail-closed).

        Расхождение блоковых состояний с составом Definition и
        зарегистрированными stateful-реализациями, некорректные
        версии/счётчики/диапазоны, нарушение согласованности курсора
        событий или не-JSON значения — StateIntegrityError.
        """
        if not isinstance(self.state_version, int) or \
                isinstance(self.state_version, bool) or \
                self.state_version < 1:
            raise StateIntegrityError(
                f"state_version: ожидается int >= 1; получено "
                f"{self.state_version!r}")
        if not isinstance(self.events_processed, int) or \
                isinstance(self.events_processed, bool) or \
                self.events_processed < 0:
            raise StateIntegrityError(
                f"events_processed: ожидается int >= 0; получено "
                f"{self.events_processed!r}")
        if not isinstance(self.event_stream_epoch, int) or \
                isinstance(self.event_stream_epoch, bool) or \
                self.event_stream_epoch < 1:
            raise StateIntegrityError(
                f"event_stream_epoch: ожидается int >= 1; получено "
                f"{self.event_stream_epoch!r}")
        if not isinstance(self.session_open, bool):
            raise StateIntegrityError(
                f"session_open: ожидается bool; получено "
                f"{type(self.session_open).__name__}")
        if self.last_price is not None:
            if isinstance(self.last_price, bool) or \
                    not isinstance(self.last_price, (int, float)) or \
                    self.last_price <= 0:
                raise StateIntegrityError(
                    "last_price: ожидается конечное положительное число "
                    f"или null; получено {self.last_price!r}")
        # Согласованность счётчика, набора event_id и курсора (H.3.1).
        if self.events_processed == 0:
            if self.last_event is not None:
                raise StateIntegrityError(
                    "согласованность нарушена: events_processed == 0, но "
                    "last_event присутствует (курсор без событий)")
            if self.processed_event_ids:
                raise StateIntegrityError(
                    "согласованность нарушена: events_processed == 0, но "
                    "processed_event_ids не пуст")
        else:
            if self.last_event is None:
                raise StateIntegrityError(
                    "согласованность нарушена: events_processed > 0, но "
                    "last_event отсутствует")
            if len(self.processed_event_ids) != self.events_processed:
                raise StateIntegrityError(
                    "согласованность нарушена: длина processed_event_ids "
                    f"({len(self.processed_event_ids)}) не равна "
                    f"events_processed ({self.events_processed})")
            last_id = self.last_event.get("event_id")
            if last_id not in self.processed_event_ids:
                raise StateIntegrityError(
                    "согласованность нарушена: event_id последнего "
                    f"события ({last_id!r}) отсутствует в "
                    "processed_event_ids")
            last_sequence = self.last_event.get("sequence_number")
            if last_sequence != self.events_processed:
                raise StateIntegrityError(
                    "согласованность нарушена: sequence_number последнего "
                    f"события ({last_sequence!r}) не равен events_processed "
                    f"({self.events_processed}) — нумерация потока "
                    "начинается с 1 и непрерывна")
        # Блоковые состояния: ровно stateful-блоки Definition с
        # зарегистрированными реализациями (H.3.1).
        keys = set(self.block_states.keys())
        unknown = sorted(keys - set(instance_ids))
        if unknown:
            raise StateIntegrityError(
                "blocks: состояния блоков содержат экземпляры, "
                "отсутствующие в definition (fail-closed): "
                + ", ".join(unknown))
        stateful = set(stateful_instance_ids)
        missing = sorted(stateful - keys)
        if missing:
            raise StateIntegrityError(
                "blocks: отсутствуют состояния ОБЯЗАТЕЛЬНЫХ "
                "stateful-блоков (fail-closed, состав определяется "
                "Definition и зарегистрированными реализациями): "
                + ", ".join(missing))
        stateless_with_state = sorted(keys - stateful)
        if stateless_with_state:
            raise StateIntegrityError(
                "blocks: stateless-блоки не имеют состояния, но "
                "block_states содержит: " + ", ".join(stateless_with_state))
        for instance_id, block_state in self.block_states.items():
            if not isinstance(block_state, Mapping):
                raise StateIntegrityError(
                    f"blocks[{instance_id!r}]: состояние блока обязано "
                    f"быть отображением; получено "
                    f"{type(block_state).__name__}")
        try:
            validate_json_value(self.payload(), "runtime state payload")
        except Exception as exc:
            raise StateIntegrityError(
                f"состояние не является безопасным JSON: {exc}") from exc


# --- snapshot -----------------------------------------------------------------

def build_snapshot_envelope(identity_payload: Mapping[str, str],
                            lifecycle_status: str,
                            state: RuntimeState) -> Mapping[str, Any]:
    """Read-only snapshot-конверт (глубоко замороженный, со штампом).

    Конверт: {snapshot_schema_version, stage, identity,
    lifecycle_status, state, content_sha256}. content_sha256 покрывает
    identity + lifecycle_status + state (без штампа) — любое повреждение
    обнаруживается при загрузке (прецедент validators.persistence H.2).
    """
    payload = {
        "snapshot_schema_version": RUNTIME_SNAPSHOT_SCHEMA_VERSION,
        "stage": SNAPSHOT_STAGE_TAG,
        "identity": dict(identity_payload),
        "lifecycle_status": lifecycle_status,
        "state": state.payload(),
    }
    stamped = stamp_document(payload)
    return deep_freeze(stamped)


def _require_str_field(value: Any, where: str, max_length: int) -> str:
    """Непустая строка ограниченной длины (StateIntegrityError)."""
    if not isinstance(value, str) or not value.strip() or \
            len(value) > max_length:
        raise StateIntegrityError(
            f"{where}: ожидается непустая строка до {max_length} "
            f"символов; получено {value!r}")
    return value


def _validate_last_event_payload(last_event: Any) -> None:
    """Строгая проверка записи last_event snapshot-состояния (H.3.1)."""
    if not isinstance(last_event, Mapping):
        raise StateIntegrityError(
            "snapshot.state.last_event: ожидается отображение или "
            "null")
    unknown_last = sorted(set(last_event.keys()) - LAST_EVENT_KEYS)
    if unknown_last:
        raise StateIntegrityError(
            "snapshot.state.last_event: неизвестные ключи "
            "(fail-closed): " + ", ".join(unknown_last))
    missing_last = sorted(LAST_EVENT_KEYS - set(last_event.keys()))
    if missing_last:
        raise StateIntegrityError(
            "snapshot.state.last_event: отсутствуют обязательные поля "
            "(fail-closed): " + ", ".join(missing_last))
    _require_str_field(last_event["event_id"],
                       "snapshot.state.last_event.event_id", 128)
    event_type = last_event["event_type"]
    if not isinstance(event_type, str) or \
            event_type not in _EVENT_TYPE_VALUES:
        raise StateIntegrityError(
            "snapshot.state.last_event.event_type: неизвестный тип "
            f"события {event_type!r} (контракт ТЗ H.3 §6)")
    try:
        require_iso_utc(last_event["event_time"],
                        "snapshot.state.last_event.event_time",
                        error=StateIntegrityError)
    except StateIntegrityError:
        raise
    except Exception as exc:  # pragma: no cover — защитный контур
        raise StateIntegrityError(
            "snapshot.state.last_event.event_time: некорректная метка: "
            f"{exc}") from exc
    sequence_number = last_event["sequence_number"]
    if isinstance(sequence_number, bool) or \
            not isinstance(sequence_number, int) or sequence_number < 1:
        raise StateIntegrityError(
            "snapshot.state.last_event.sequence_number: ожидается целое "
            f"число >= 1; получено {sequence_number!r}")
    _require_str_field(last_event["source"],
                       "snapshot.state.last_event.source", 128)


def validate_snapshot_envelope(envelope: Mapping[str, Any]) \
        -> "Tuple[dict, str, dict]":
    """Строгая проверка snapshot-конверта (fail-closed).

    Допустимы КАК замороженные конверты (метод snapshot()), ТАК и
    обычные dict (загруженные из файла). Возвращает (identity_payload,
    lifecycle_status, state_payload). Любое повреждение структуры,
    полей, типов, диапазонов или согласованности — StateIntegrityError;
    несовместимая версия формата состояния — StateVersionMismatch;
    неизвестный lifecycle_status — StateIntegrityError (политика
    ВОССТАНОВЛЕНИЯ конкретных статусов применяется экземпляром,
    см. RuntimeInstance.restore_snapshot).
    """
    envelope = jsonable_copy(envelope)
    if not isinstance(envelope, Mapping):
        raise StateIntegrityError(
            "snapshot: ожидается отображение; получено "
            f"{type(envelope).__name__}")
    if envelope.get("snapshot_schema_version") != \
            RUNTIME_SNAPSHOT_SCHEMA_VERSION:
        raise StateIntegrityError(
            "snapshot: snapshot_schema_version "
            f"{envelope.get('snapshot_schema_version')!r} не "
            f"поддерживается; поддерживается ровно "
            f"{RUNTIME_SNAPSHOT_SCHEMA_VERSION!r}")
    try:
        verify_document_stamp(dict(envelope))
    except PersistenceError as exc:
        raise StateIntegrityError(
            f"snapshot: целостность нарушена: {exc}") from exc
    for key in ("identity", "lifecycle_status", "state"):
        if key not in envelope:
            raise StateIntegrityError(
                f"snapshot: отсутствует '{key}' (fail-closed)")
    identity = envelope["identity"]
    if not isinstance(identity, Mapping):
        raise StateIntegrityError(
            "snapshot.identity: ожидается отображение; получено "
            f"{type(identity).__name__}")
    lifecycle_status = envelope["lifecycle_status"]
    if not isinstance(lifecycle_status, str) or \
            lifecycle_status not in _LIFECYCLE_STATUS_VALUES:
        raise StateIntegrityError(
            "snapshot.lifecycle_status: неизвестный статус "
            f"{lifecycle_status!r} (fail-closed: допустимы только "
            "статусы модели жизненного цикла ТЗ H.3 §5: "
            + ", ".join(sorted(_LIFECYCLE_STATUS_VALUES)) + ")")
    state = envelope["state"]
    if not isinstance(state, Mapping):
        raise StateIntegrityError(
            "snapshot.state: ожидается отображение; получено "
            f"{type(state).__name__}")
    unknown_state_keys = sorted(set(state.keys()) - STATE_PAYLOAD_KEYS)
    if unknown_state_keys:
        raise StateIntegrityError(
            "snapshot.state: неизвестные ключи (fail-closed): "
            + ", ".join(unknown_state_keys))
    # Все обязательные поля присутствуют (H.3.1: отсутствие любого
    # обязательного поля — контролируемая ошибка, не KeyError).
    missing_state_keys = sorted(STATE_PAYLOAD_KEYS - set(state.keys()))
    if missing_state_keys:
        raise StateIntegrityError(
            "snapshot.state: отсутствуют обязательные поля (fail-closed): "
            + ", ".join(missing_state_keys))
    if state["schema_version"] != RUNTIME_STATE_SCHEMA_VERSION:
        raise StateVersionMismatch(
            "snapshot.state: schema_version "
            f"{state['schema_version']!r} не поддерживается; "
            "поддерживается ровно "
            f"{RUNTIME_STATE_SCHEMA_VERSION!r} (несовместимый формат "
            "состояния не восстанавливается автоматически)")
    state_version = state["state_version"]
    if isinstance(state_version, bool) or not isinstance(state_version, int) \
            or state_version < 1:
        raise StateIntegrityError(
            f"snapshot.state.state_version: ожидается int >= 1; получено "
            f"{state_version!r}")
    stream_epoch = state["event_stream_epoch"]
    if isinstance(stream_epoch, bool) or not isinstance(stream_epoch, int) \
            or stream_epoch < 1:
        raise StateIntegrityError(
            "snapshot.state.event_stream_epoch: ожидается int >= 1; "
            f"получено {stream_epoch!r}")
    events_processed = state["events_processed"]
    if isinstance(events_processed, bool) or \
            not isinstance(events_processed, int) or events_processed < 0:
        raise StateIntegrityError(
            "snapshot.state.events_processed: ожидается int >= 0; "
            f"получено {events_processed!r}")
    if not isinstance(state["session_open"], bool):
        raise StateIntegrityError(
            "snapshot.state.session_open: ожидается bool; получено "
            f"{type(state['session_open']).__name__}")
    last_price = state["last_price"]
    if last_price is not None:
        try:
            validate_price_value(last_price, "snapshot.state.last_price")
        except Exception as exc:
            raise StateIntegrityError(
                f"snapshot.state.last_price: {exc}") from exc
    last_bar = state["last_bar"]
    if last_bar is not None:
        try:
            validate_bar_payload(last_bar, "snapshot.state.last_bar")
        except Exception as exc:
            raise StateIntegrityError(
                f"snapshot.state.last_bar: {exc}") from exc
    last_event = state["last_event"]
    if last_event is not None:
        _validate_last_event_payload(last_event)
    blocks = state["blocks"]
    if not isinstance(blocks, Mapping):
        raise StateIntegrityError(
            "snapshot.state.blocks: ожидается отображение")
    for instance_id, block_state in blocks.items():
        if not isinstance(block_state, Mapping):
            raise StateIntegrityError(
                f"snapshot.state.blocks[{instance_id!r}]: состояние "
                "блока обязано быть отображением; получено "
                f"{type(block_state).__name__}")
    ids = state["processed_event_ids"]
    if not isinstance(ids, list) or \
            any(not isinstance(item, str) for item in ids):
        raise StateIntegrityError(
            "snapshot.state.processed_event_ids: ожидается список строк")
    for item in ids:
        _require_str_field(item,
                           "snapshot.state.processed_event_ids: элемент",
                           128)
    # Повторы отклоняются ДО преобразования в frozenset (H.3.1).
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        raise StateIntegrityError(
            "snapshot.state.processed_event_ids: повторяющиеся "
            "идентификаторы событий (fail-closed): "
            + ", ".join(duplicates))
    # Согласованность счётчика, набора event_id и курсора (H.3.1).
    if events_processed == 0:
        if last_event is not None:
            raise StateIntegrityError(
                "snapshot.state: согласованность нарушена: "
                "events_processed == 0, но last_event присутствует")
        if ids:
            raise StateIntegrityError(
                "snapshot.state: согласованность нарушена: "
                "events_processed == 0, но processed_event_ids не пуст")
    else:
        if last_event is None:
            raise StateIntegrityError(
                "snapshot.state: согласованность нарушена: "
                "events_processed > 0, но last_event отсутствует")
        if len(ids) != events_processed:
            raise StateIntegrityError(
                "snapshot.state: согласованность нарушена: длина "
                f"processed_event_ids ({len(ids)}) не равна "
                f"events_processed ({events_processed})")
        if last_event["event_id"] not in set(ids):
            raise StateIntegrityError(
                "snapshot.state: согласованность нарушена: event_id "
                "последнего события отсутствует в processed_event_ids")
        if last_event["sequence_number"] != events_processed:
            raise StateIntegrityError(
                "snapshot.state: согласованность нарушена: "
                "sequence_number последнего события не равен "
                "events_processed (нумерация потока начинается с 1 "
                "и непрерывна)")
    return dict(identity), lifecycle_status, jsonable_copy(state)


def rebuild_state_from_payload(state_payload: Mapping[str, Any],
                               instance_ids: Tuple[str, ...],
                               stateful_instance_ids: Tuple[str, ...]) \
        -> RuntimeState:
    """Сборка RuntimeState из проверенного payload (после валидации)."""
    state = RuntimeState(
        state_version=state_payload["state_version"],
        event_stream_epoch=state_payload["event_stream_epoch"],
        events_processed=state_payload["events_processed"],
        last_event=deep_freeze(state_payload["last_event"])
        if state_payload["last_event"] is not None else None,
        session_open=state_payload["session_open"],
        last_price=state_payload["last_price"],
        last_bar=deep_freeze(state_payload["last_bar"])
        if state_payload["last_bar"] is not None else None,
        block_states=types.MappingProxyType({
            instance_id: deep_freeze(dict(block_state))
            for instance_id, block_state in
            state_payload["blocks"].items()
        }),
        processed_event_ids=frozenset(
            state_payload["processed_event_ids"]),
    )
    state.integrity_check(instance_ids, stateful_instance_ids)
    return state

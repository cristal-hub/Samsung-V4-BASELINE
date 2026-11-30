# strategy_runtime/state.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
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
#     экземпляра, identity Definition/Profile, структуру и целостность
#     (content_sha256); повреждённое или несовместимое состояние
#     отклоняется.
#
# СХЕМА СОСТОЯНИЯ runtime_state_v1 (поля canonical payload):
#   schema_version      — версия схемы ("runtime_state_v1");
#   state_version       — монотонная версия состояния (int >= 1);
#   events_processed    — число обработанных событий (int >= 0);
#   last_event          — {event_id, event_type, event_time,
#                          sequence_number, source} | None;
#   session_open        — флаг открытой сессии (bool);
#   last_price          — последняя нормализованная цена | None;
#   last_bar            — последняя закрытая свеча (frozen mapping) | None;
#   blocks              — {instance_id: состояние блока (frozen mapping)};
#   processed_event_ids — отсортированный перечень обработанных event_id
#                          (контроль повторной доставки).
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
from validators.persistence import (
    CONTENT_SHA256_KEY,
    stamp_document,
    verify_document_stamp,
)

from .errors import StateIntegrityError, StateVersionMismatch
from .events import RuntimeEvent

# Версии схем (несовместимые форматы не мигрируют автоматически).
RUNTIME_STATE_SCHEMA_VERSION = "runtime_state_v1"
RUNTIME_SNAPSHOT_SCHEMA_VERSION = "runtime_snapshot_v1"

SNAPSHOT_STAGE_TAG = "H.3"

# Ключи canonical payload состояния (строгая структура snapshot).
STATE_PAYLOAD_KEYS = frozenset({
    "schema_version", "state_version", "events_processed", "last_event",
    "session_open", "last_price", "last_bar", "blocks",
    "processed_event_ids",
})
LAST_EVENT_KEYS = frozenset({
    "event_id", "event_type", "event_time", "sequence_number", "source",
})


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

    # --- каноническое представление ------------------------------------------

    def payload(self) -> "dict[str, Any]":
        """Canonical JSON-совместимый payload состояния (без identity).

        runtime_instance_id в payload сознательно НЕ входит: случайно
        сгенерированный идентификатор экземпляра не влияет на
        стратегическое вычисление (ТЗ H.3 §9) — два экземпляра с
        одинаковыми Definition/Profile/событиями имеют ПОБИТОВО
        одинаковый payload состояния.
        """
        return {
            "schema_version": RUNTIME_STATE_SCHEMA_VERSION,
            "state_version": self.state_version,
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
        last_event формируется из контракта события.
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
                   block_initial_states: Mapping[str, Mapping[str, Any]]) \
            -> "RuntimeState":
        """Свежее состояние после reset (накопленное теряется)."""
        return RuntimeState(
            state_version=new_state_version,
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

    def integrity_check(self, instance_ids: Tuple[str, ...]) -> None:
        """Проверка инвариантов состояния (fail-closed).

        Расхождение блоковых состояний с составом definition,
        некорректные версии/счётчики или не-JSON значения —
        StateIntegrityError.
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
        unknown = sorted(set(self.block_states.keys()) - set(instance_ids))
        if unknown:
            raise StateIntegrityError(
                "blocks: состояния блоков содержат экземпляры, "
                "отсутствующие в definition (fail-closed): "
                + ", ".join(unknown))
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


def validate_snapshot_envelope(envelope: Mapping[str, Any]) \
        -> "Tuple[dict, dict]":
    """Строгая проверка snapshot-конверта (fail-closed).

    Допустимы КАК замороженные конверты (метод snapshot()), ТАК и
    обычные dict (загруженные из файла). Возвращает (identity_payload,
    state_payload). Любое повреждение — StateIntegrityError;
    несовместимая версия формата состояния — StateVersionMismatch.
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
    if state.get("schema_version") != RUNTIME_STATE_SCHEMA_VERSION:
        raise StateVersionMismatch(
            "snapshot.state: schema_version "
            f"{state.get('schema_version')!r} не поддерживается; "
            "поддерживается ровно "
            f"{RUNTIME_STATE_SCHEMA_VERSION!r} (несовместимый формат "
            "состояния не восстанавливается автоматически)")
    state_version = state.get("state_version")
    if isinstance(state_version, bool) or not isinstance(state_version, int) \
            or state_version < 1:
        raise StateIntegrityError(
            f"snapshot.state.state_version: ожидается int >= 1; получено "
            f"{state_version!r}")
    last_event = state.get("last_event")
    if last_event is not None:
        if not isinstance(last_event, Mapping):
            raise StateIntegrityError(
                "snapshot.state.last_event: ожидается отображение или "
                "null")
        unknown_last = sorted(set(last_event.keys()) - LAST_EVENT_KEYS)
        if unknown_last:
            raise StateIntegrityError(
                "snapshot.state.last_event: неизвестные ключи "
                "(fail-closed): " + ", ".join(unknown_last))
    blocks = state.get("blocks")
    if not isinstance(blocks, Mapping):
        raise StateIntegrityError(
            "snapshot.state.blocks: ожидается отображение")
    ids = state.get("processed_event_ids")
    if not isinstance(ids, list) or \
            any(not isinstance(item, str) for item in ids):
        raise StateIntegrityError(
            "snapshot.state.processed_event_ids: ожидается список строк")
    return dict(identity), jsonable_copy(state)


def rebuild_state_from_payload(state_payload: Mapping[str, Any],
                               instance_ids: Tuple[str, ...]) \
        -> RuntimeState:
    """Сборка RuntimeState из проверенного payload (после валидации)."""
    state = RuntimeState(
        state_version=state_payload["state_version"],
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
    state.integrity_check(instance_ids)
    return state

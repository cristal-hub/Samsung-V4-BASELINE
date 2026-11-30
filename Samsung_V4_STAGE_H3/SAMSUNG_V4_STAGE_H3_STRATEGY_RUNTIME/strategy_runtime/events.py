# strategy_runtime/events.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# STRATEGY RUNTIME — контракт нормализованного рыночного события.
#
# КОНТРАКТ (ТЗ H.3 §6): event_id, event_type, instrument_id, event_time,
# sequence_number, payload, source/run identity. Минимальный набор типов:
#   MARKET_DATA_UPDATE — нормализованное обновление цены (тик/котировка);
#   BAR_CLOSED         — событие закрытия бара (основной шаг исполнения);
#   SESSION_STARTED    — открытие торговой сессии;
#   SESSION_ENDED      — закрытие торговой сессии;
#   RESET_REQUESTED    — явный запрос сброса экземпляра.
# Набор расширяется ТОЛЬКО новой записью в RuntimeEventType и её
# payload-схемы (закрытый перечень, fail-closed: неизвестный тип события
# отклоняется, а не «молча пропускается»).
#
# ОБОСНОВАНИЕ НАБОРА: MARKET_DATA_UPDATE + BAR_CLOSED покрывают два
# режима будущего использования (исторический — BAR_CLOSED, виртуальный —
# оба); SESSION_STARTED/ENDED дают детерминированные границы сессии без
# системного времени; RESET_REQUESTED даёт событийную форму управления
# жизненным циклом наряду с явным API reset(). Торговых событий (orders,
# fills) в H.3 НЕ существует — исполнение вне скоупа этапа.
#
# ПОЛИТИКИ (ТЗ H.3 §6, реализуются в RuntimeInstance.process_event):
#   * проверка принадлежности события инструменту (InstrumentMismatch);
#   * проверка непрерывности sequence_number (OutOfOrderEvent);
#   * контроль повторной доставки event_id (DuplicateEvent);
#   * контроль временного порядка: event_time обязана быть НЕ МЕНЬШЕ
#     времени предыдущего обработанного события (немонотонность —
#     OutOfOrderEvent; равенство допускается — MARKET_DATA_UPDATE и
#     BAR_CLOSED одного шага могут нести одну метку);
#   * payload строго соответствует схеме типа события; неизвестные поля
#     запрещены (fail-closed, прецедент check_unknown_keys H.2).
#
# БЕЗОПАСНОСТЬ: только stdlib; payload замораживается рекурсивно
# (validators.immutability.deep_freeze) — внешние ссылки не разделяются
# с событием; никаких сетевых/файловых/брокерских операций.

from __future__ import annotations

import enum
import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

from validators.canonical import validate_json_value
from validators.immutability import deep_freeze, jsonable_copy
from validators.ids import require_id, require_iso_utc

from .errors import InvalidEvent

# --- типы событий -----------------------------------------------------------

class RuntimeEventType(str, enum.Enum):
    """Минимальный набор типов нормализованных событий (ТЗ H.3 §6)."""

    MARKET_DATA_UPDATE = "MARKET_DATA_UPDATE"
    BAR_CLOSED = "BAR_CLOSED"
    SESSION_STARTED = "SESSION_STARTED"
    SESSION_ENDED = "SESSION_ENDED"
    RESET_REQUESTED = "RESET_REQUESTED"


# --- схемы payload -----------------------------------------------------------

# Ключи payload по типу события (ровно эти наборы; неизвестные ключи
# запрещены).
SESSION_PAYLOAD_KEYS = frozenset()
MARKET_DATA_UPDATE_PAYLOAD_KEYS = frozenset({"price"})
BAR_CLOSED_PAYLOAD_KEYS = frozenset({"bar"})
RESET_PAYLOAD_KEYS = frozenset()

# Ключи элемента bar события BAR_CLOSED.
BAR_KEYS = frozenset({"open", "high", "low", "close", "volume"})

_PAYLOAD_SCHEMAS: "Mapping[RuntimeEventType, frozenset]" = {
    RuntimeEventType.MARKET_DATA_UPDATE: MARKET_DATA_UPDATE_PAYLOAD_KEYS,
    RuntimeEventType.BAR_CLOSED: BAR_CLOSED_PAYLOAD_KEYS,
    RuntimeEventType.SESSION_STARTED: SESSION_PAYLOAD_KEYS,
    RuntimeEventType.SESSION_ENDED: SESSION_PAYLOAD_KEYS,
    RuntimeEventType.RESET_REQUESTED: RESET_PAYLOAD_KEYS,
}


def parse_event_time(value: str, field_name: str = "event_time") \
        -> datetime:
    """Разбор ISO-8601 UTC метки (формат и корректность — require_iso_utc).

    Возвращает timezone-aware datetime (UTC) для детерминированного
    сравнения временного порядка независимо от точности долей секунды.
    """
    require_iso_utc(value, field_name, error=InvalidEvent)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:  # pragma: no cover — формат уже проверен
        raise InvalidEvent(
            f"{field_name}: некорректная метка {value!r}: {exc}") from exc


def _validate_price(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidEvent(
            f"{where}: ожидается число (bool запрещён); получено "
            f"{type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise InvalidEvent(f"{where}: NaN/Infinity запрещены")
    if result <= 0.0:
        raise InvalidEvent(
            f"{where}: цена обязана быть конечным положительным числом; "
            f"получено {result!r}")
    return result


def _validate_bar(bar: Any, where: str) -> None:
    if not isinstance(bar, Mapping):
        raise InvalidEvent(
            f"{where}: ожидается отображение свечи; получено "
            f"{type(bar).__name__}")
    unknown = sorted(set(bar.keys()) - BAR_KEYS)
    if unknown:
        raise InvalidEvent(
            f"{where}: неизвестные ключи свечи (fail-closed): "
            + ", ".join(unknown))
    for key in BAR_KEYS:
        if key not in bar:
            raise InvalidEvent(f"{where}: отсутствует '{key}'")
    opens = _validate_price(bar["open"], f"{where}.open")
    highs = _validate_price(bar["high"], f"{where}.high")
    lows = _validate_price(bar["low"], f"{where}.low")
    closes = _validate_price(bar["close"], f"{where}.close")
    volume = bar["volume"]
    if isinstance(volume, bool) or not isinstance(volume, (int, float)):
        raise InvalidEvent(
            f"{where}.volume: ожидается число; получено "
            f"{type(volume).__name__}")
    if not math.isfinite(float(volume)) or float(volume) < 0.0:
        raise InvalidEvent(
            f"{where}.volume: ожидается конечное неотрицательное число; "
            f"получено {volume!r}")
    if highs < max(opens, closes) or lows > min(opens, closes) \
            or highs < lows:
        raise InvalidEvent(
            f"{where}: нарушена OHLC-геометрия "
            f"(high={highs!r}, low={lows!r}, open={opens!r}, "
            f"close={closes!r})")


@dataclass(frozen=True)
class RuntimeEvent:
    """Иммутабельное нормализованное событие (контракт ТЗ H.3 §6).

    Создание — через from_mapping (строгая валидация, fail-closed);
    payload хранится рекурсивно замороженным, внешние ссылки не
    разделяются с событием.
    """

    event_id: str
    event_type: RuntimeEventType
    instrument_id: str
    event_time: str
    sequence_number: int
    payload: Mapping[str, Any]
    source: str

    def as_dict(self) -> "dict[str, Any]":
        """Независимая JSON-совместимая копия события."""
        return {
            "event_id": self.event_id,
            "event_type": self.event_type.value,
            "instrument_id": self.instrument_id,
            "event_time": self.event_time,
            "sequence_number": self.sequence_number,
            "payload": jsonable_copy(self.payload),
            "source": self.source,
        }

    # --- строгая сборка ------------------------------------------------------

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "RuntimeEvent":
        """Строгая сборка события из отображения (fail-closed).

        Любое нарушение структуры, типов, payload-схемы или значений —
        InvalidEvent; частично валидное событие не существует.
        """
        if not isinstance(mapping, Mapping):
            raise InvalidEvent(
                "event: ожидается отображение; получено "
                f"{type(mapping).__name__}")
        event_keys = frozenset({
            "event_id", "event_type", "instrument_id", "event_time",
            "sequence_number", "payload", "source",
        })
        unknown = sorted(set(mapping.keys()) - event_keys)
        if unknown:
            raise InvalidEvent(
                "event: неизвестные ключи (fail-closed): "
                + ", ".join(unknown))
        for key in ("event_id", "event_type", "instrument_id",
                    "event_time", "sequence_number", "payload", "source"):
            if key not in mapping:
                raise InvalidEvent(f"event: отсутствует '{key}'")

        event_id = mapping["event_id"]
        if not isinstance(event_id, str) or not event_id.strip() \
                or len(event_id) > 128:
            raise InvalidEvent(
                "event_id: ожидается непустая строка до 128 символов; "
                f"получено {event_id!r}")

        event_type_raw = mapping["event_type"]
        if isinstance(event_type_raw, RuntimeEventType):
            event_type = event_type_raw
        elif isinstance(event_type_raw, str):
            try:
                event_type = RuntimeEventType(event_type_raw)
            except ValueError as exc:
                raise InvalidEvent(
                    f"event_type: неизвестный тип {event_type_raw!r}; "
                    "допустимо: "
                    + ", ".join(t.value for t in RuntimeEventType)
                    + " (расширение набора — отдельное изменение "
                    "контракта)") from exc
        else:
            raise InvalidEvent(
                f"event_type: ожидается строка; получено "
                f"{type(event_type_raw).__name__}")

        instrument_id = require_id(mapping["instrument_id"],
                                   "event.instrument_id",
                                   error=InvalidEvent)
        event_time = require_iso_utc(mapping["event_time"],
                                     "event.event_time",
                                     error=InvalidEvent)
        sequence_number = mapping["sequence_number"]
        if isinstance(sequence_number, bool) or \
                not isinstance(sequence_number, int) or \
                sequence_number < 1:
            raise InvalidEvent(
                "sequence_number: ожидается целое число >= 1 (bool "
                f"запрещён); получено {sequence_number!r}")
        source = mapping["source"]
        if not isinstance(source, str) or not source.strip() or \
                len(source) > 128:
            raise InvalidEvent(
                "source: ожидается непустая строка до 128 символов "
                "(identity источника/прогона); получено "
                f"{source!r}")

        payload = mapping["payload"]
        if not isinstance(payload, Mapping):
            raise InvalidEvent(
                f"payload: ожидается отображение; получено "
                f"{type(payload).__name__}")
        expected_keys = _PAYLOAD_SCHEMAS[event_type]
        unknown_payload = sorted(set(payload.keys()) - expected_keys)
        if unknown_payload:
            raise InvalidEvent(
                f"payload[{event_type.value}]: неизвестные ключи "
                "(payload-схема события строгая, fail-closed): "
                + ", ".join(unknown_payload))
        for key in expected_keys:
            if key not in payload:
                raise InvalidEvent(
                    f"payload[{event_type.value}]: отсутствует '{key}'")
        try:
            validate_json_value(dict(payload), "event.payload")
        except InvalidEvent:
            raise
        except Exception as exc:
            raise InvalidEvent(
                f"payload[{event_type.value}]: не является безопасным "
                f"JSON-значением: {exc}") from exc
        if event_type is RuntimeEventType.MARKET_DATA_UPDATE:
            _validate_price(payload["price"], "payload.price")
        elif event_type is RuntimeEventType.BAR_CLOSED:
            _validate_bar(payload["bar"], "payload.bar")

        return cls(
            event_id=event_id,
            event_type=event_type,
            instrument_id=instrument_id,
            event_time=event_time,
            sequence_number=sequence_number,
            payload=deep_freeze(dict(payload)),
            source=source,
        )


def make_event(event_id: str, event_type: RuntimeEventType,
               instrument_id: str, event_time: str, sequence_number: int,
               payload: Any, source: str) -> RuntimeEvent:
    """Удобный конструктор события (эквивалент from_mapping).

    payload передаётся как есть: валидация (в том числе отказ
    не-отображениям) выполняется в RuntimeEvent.from_mapping.
    """
    return RuntimeEvent.from_mapping({
        "event_id": event_id,
        "event_type": event_type,
        "instrument_id": instrument_id,
        "event_time": event_time,
        "sequence_number": sequence_number,
        "payload": payload,
        "source": source,
    })

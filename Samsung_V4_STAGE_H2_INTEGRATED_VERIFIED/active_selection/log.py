# active_selection/log.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Журнал назначений: append-only, записи иммутабельны.
#
# ТЗ H.2 §8 требование 5: «Должна сохраняться история изменений
# назначения либо неизменяемые записи выбора». Реализовано:
#   * SelectionLog — append-only журнал в памяти;
#   * SelectionLogStore — write-once JSON-файлы (по записи на файл,
#     прецедент sidecar G.2: перезапись запрещена, атомарная запись);
#   * загрузка журнала из каталога восстанавливает историю с проверкой
#     целостности каждой записи.
#
# Разрешение текущего назначения (ТЗ §8 требование 6):
#   * точное INSTRUMENT-совпадение (figi, ticker) имеет приоритет;
#   * иначе последнее GLOBAL-назначение;
#   * иначе NoActiveSelectionError (никогда не случайный профиль).

from __future__ import annotations

import os
from typing import List, Optional, Tuple

from validators.errors import NoActiveSelectionError, SelectionError
from validators.persistence import (
    load_json_file,
    verify_document_stamp,
    write_document_once,
)

from .model import SelectionRecord

_SELECTION_FILE_SUFFIX = ".selection.json"


class SelectionLog:
    """Append-only журнал записей назначения (иммутабельные записи)."""

    def __init__(self) -> None:
        self._records: List[SelectionRecord] = []

    def append(self, record: SelectionRecord) -> SelectionRecord:
        if not isinstance(record, SelectionRecord):
            raise SelectionError(
                "selection log: ожидается SelectionRecord; получено "
                f"{type(record).__name__}")
        expected_id = f"SEL-{len(self._records) + 1:06d}"
        if record.selection_id != expected_id:
            raise SelectionError(
                f"selection_id {record.selection_id!r} не соответствует "
                f"монотонной нумерации журнала ({expected_id!r})")
        self._records.append(record)
        return record

    def history(self) -> Tuple[SelectionRecord, ...]:
        """Полная история в порядке назначения (иммутабельный кортеж)."""
        return tuple(self._records)

    def current_for_instrument(self, figi: str, ticker: str) -> SelectionRecord:
        """Актуальное назначение инструмента (приоритет INSTRUMENT > GLOBAL)."""
        for record in reversed(self._records):
            scope = record.scope
            if scope.get("scope_type") == "INSTRUMENT" and \
                    scope.get("figi") == figi and \
                    scope.get("ticker") == ticker:
                return record
        for record in reversed(self._records):
            if record.scope.get("scope_type") == "GLOBAL":
                return record
        raise NoActiveSelectionError(
            f"для инструмента figi={figi!r}, ticker={ticker!r} корректное "
            "назначение отсутствует (fail-closed: случайный профиль "
            "не выбирается; выполните явную активацию)")

    def current_global(self) -> SelectionRecord:
        """Последнее GLOBAL-назначение (без инструментального override)."""
        for record in reversed(self._records):
            if record.scope.get("scope_type") == "GLOBAL":
                return record
        raise NoActiveSelectionError(
            "GLOBAL-назначение отсутствует (fail-closed: случайный "
            "профиль не выбирается)")

    def history_for_instrument(self, figi: str,
                               ticker: str) -> Tuple[SelectionRecord, ...]:
        """История назначений конкретного инструмента в порядке времени."""
        return tuple(
            record for record in self._records
            if record.scope.get("scope_type") == "INSTRUMENT"
            and record.scope.get("figi") == figi
            and record.scope.get("ticker") == ticker)


class SelectionLogStore:
    """Write-once файловое хранение журнала (по файлу на запись)."""

    def __init__(self, directory: str) -> None:
        if not isinstance(directory, str) or not directory.strip():
            raise SelectionError(
                "selection store: требуется непустой путь каталога")
        if not os.path.isdir(directory):
            raise SelectionError(
                f"selection store: каталог {directory!r} не существует "
                "(fail-closed: структура не создаётся молча)")
        self._directory = directory

    def save(self, record: SelectionRecord) -> str:
        stamped = dict(record.as_dict())
        # Целостность файла: content_sha256 по документу БЕЗ штампа
        # (сам штамп добавляется write-stamp-функцией persistence).
        from validators.persistence import stamp_document
        target = write_document_once(
            stamp_document(stamped), self._directory,
            f"{record.selection_id}{_SELECTION_FILE_SUFFIX}")
        return target

    def load_all(self) -> SelectionLog:
        """Восстановление журнала из каталога (fail-closed).

        Файлы читаются в отсортированном порядке имён (SEL-нумерация
        монотонна); любой повреждённый или посторонний .selection.json
        файл — SelectionError.
        """
        names = sorted(name for name in os.listdir(self._directory)
                       if name.endswith(_SELECTION_FILE_SUFFIX))
        log = SelectionLog()
        for name in names:
            data = load_json_file(os.path.join(self._directory, name))
            verify_document_stamp(data)
            # Штамп целостности — служебное поле файла: перед строгой
            # сборкой записи он отделяется (проверка уже выполнена).
            data.pop("content_sha256", None)
            log.append(SelectionRecord.from_mapping(data))
        return log


def now_utc_iso() -> str:
    """Текущий момент UTC (ISO-8601) — ТОЛЬКО метаданные записи
    (activated_at_utc); в profile_hash/config_hash НЕ входит
    (прецедент sidecar.now_utc_iso G.2, правило 3)."""
    import datetime
    return datetime.datetime.now(
        datetime.timezone.utc).isoformat(timespec="seconds") \
        .replace("+00:00", "Z")

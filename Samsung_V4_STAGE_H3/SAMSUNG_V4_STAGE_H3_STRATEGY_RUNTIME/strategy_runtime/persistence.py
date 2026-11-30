# strategy_runtime/persistence.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# STRATEGY RUNTIME — минимальный локальный persistence-адаптер snapshot.
#
# РЕШЕНИЕ О ГРАНИЦЕ (ТЗ H.3 §12): полноценная база данных НЕ создаётся.
# Реализован МИНИМАЛЬНЫЙ локальный адаптер, достаточный для корректной
# проверки сериализации, версионирования формата, целостности и
# безопасной загрузки. Обоснование: snapshot-конверт уже несёт полную
# проверяемую целостность (content_sha256 поверх identity+state,
# прецедент validators.persistence H.2); файловому хранилищу остаётся
# обеспечить write-once, атомарность записи и отказ от повреждённых
# артефактов — всё это принято в validators.persistence, адаптер
# ПОВТОРНО ИСПОЛЬЗУЕТ его функции и не дублирует логику.
#
# ТРЕБОВАНИЯ (ТЗ H.3 §12) -> реализация:
#   * сериализация состояния            — canonical JSON (H.2);
#   * версия формата                    — snapshot_schema_version/state
#                                         schema_version (проверяются
#                                         при загрузке);
#   * проверка целостности              — content_sha256 (state);
#   * идентификация экземпляра          — identity в конверте;
#   * защита от частичной записи        — tempfile + os.replace
#                                         (write_document_once H.2);
#   * безопасная загрузка               — strict-валидация; damaged
#                                         snapshot отклоняется.
#
# БЕЗОПАСНОСТЬ: операции выполняются ТОЛЬКО с явно переданным каталогом;
# перезапись существующих артефактов запрещена (write-once); окружение
# и секреты не читаются; никаких сетевых/брокерских операций.

from __future__ import annotations

import os
from typing import Any, Mapping

from validators.errors import PersistenceError
from validators.immutability import jsonable_copy
from validators.persistence import (
    load_json_file,
    write_document_once,
)

from .errors import StateIntegrityError
from .instance import RuntimeInstance
from .state import RUNTIME_SNAPSHOT_SCHEMA_VERSION, validate_snapshot_envelope


class SnapshotStore:
    """Write-once локальное хранилище snapshot-конвертов экземпляров."""

    def __init__(self, directory: str) -> None:
        if not isinstance(directory, str) or not directory.strip():
            raise StateIntegrityError(
                "directory: непустой путь к СУЩЕСТВУЮЩЕМУ каталогу "
                "требуется (структура не создаётся молча)")
        if not os.path.isdir(directory):
            raise StateIntegrityError(
                f"directory {directory!r} не существует или не каталог "
                "(fail-closed: структура не создаётся молча)")
        self._directory = directory

    def _filename(self, runtime_instance_id: str) -> str:
        if not isinstance(runtime_instance_id, str) or \
                not runtime_instance_id or "/" in runtime_instance_id \
                or "\\" in runtime_instance_id or \
                runtime_instance_id in (".", ".."):
            raise StateIntegrityError(
                f"runtime_instance_id {runtime_instance_id!r}: "
                "недопустимое имя артефакта")
        return f"{runtime_instance_id}.snapshot.json"

    def save(self, instance: RuntimeInstance) -> str:
        """Write-once сохранение snapshot экземпляра (атомарно).

        Перезапись существующего snapshot ЗАПРЕЩЕНА: история
        восстановления не переписывается задним числом.
        """
        envelope = instance.snapshot()
        path = write_document_once(
            jsonable_copy(envelope),
            self._directory,
            self._filename(instance.runtime_instance_id),
        )
        return path

    def load(self, runtime_instance_id: str) -> Mapping[str, Any]:
        """Безопасная загрузка snapshot (строгая валидация, fail-closed).

        Повреждённый файл (битый JSON, нарушенный штамп, чужая версия
        формата) отклоняется; никакого «ремонта на лету» не существует.
        """
        path = os.path.join(self._directory,
                            self._filename(runtime_instance_id))
        try:
            document = load_json_file(path)
        except PersistenceError as exc:
            raise StateIntegrityError(
                f"snapshot {runtime_instance_id!r}: загрузка "
                f"отклонена: {exc}") from exc
        if document.get("snapshot_schema_version") != \
                RUNTIME_SNAPSHOT_SCHEMA_VERSION:
            raise StateIntegrityError(
                f"snapshot {runtime_instance_id!r}: неизвестная версия "
                "формата конверта — загрузка отклонена (fail-closed)")
        # Строгая проверка структуры и штампа (StateVersionMismatch /
        # StateIntegrityError при несовместимости/повреждении).
        validate_snapshot_envelope(document)
        return document

    def has(self, runtime_instance_id: str) -> bool:
        return os.path.isfile(os.path.join(
            self._directory, self._filename(runtime_instance_id)))

# validators/persistence.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Целостность и запись документов H.2 (JSON-артефакты).
#
# ПРЕЦЕДЕНТЫ:
#   * content_sha256: USER_STRATEGY_SWITCHING_DESIGN.md §1 (H.1) —
#     «каждый файл несёт content_sha256 (вычисляется при сохранении и
#     проверяется при загрузке — повреждение файла обнаруживается,
#     а не 'поправляется' на лету)»;
#   * write-once + атомарная запись: research/identity_sidecar.py
#     (Stage G.2) — перезапись запрещена, временный файл + os.replace.
#
# ОГРАНИЧЕНИЯ БЕЗОПАСНОСТИ:
#   * файловые операции выполняются ТОЛЬКО с явно переданными путями;
#   * никаких чтений окружения, секретов и .env;
#   * запись — только в СУЩЕСТВУЮЩИЙ каталог (автосоздание структуры
#     запрещено — прецедент sidecar G.2).

from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Mapping

from .canonical import canonical_json, validate_json_value
from .errors import PersistenceError

# Имя поля штампа целостности внутри документа.
CONTENT_SHA256_KEY = "content_sha256"


def stamp_document(document: Mapping[str, Any]) -> dict:
    """Добавляет content_sha256 (канонический JSON документа БЕЗ штампа).

    Исходное отображение не изменяется; возвращается НОВЫЙ dict.
    """
    validate_json_value(document, "document")
    payload = dict(document)
    payload.pop(CONTENT_SHA256_KEY, None)
    stamped = dict(payload)
    stamped[CONTENT_SHA256_KEY] = _payload_sha256(payload)
    return stamped


def verify_document_stamp(document: Mapping[str, Any]) -> str:
    """Проверка штампа целостности. Возвращает content_sha256.

    Расхождение (повреждение или ручная правка задним числом) —
    PersistenceError; никакой автоматической починки не существует.
    """
    if not isinstance(document, Mapping):
        raise PersistenceError(
            "document: ожидается отображение; получено "
            f"{type(document).__name__}")
    if CONTENT_SHA256_KEY not in document:
        raise PersistenceError(
            f"document: отсутствует {CONTENT_SHA256_KEY} — загрузка "
            "без проверяемой целостности запрещена (fail-closed)")
    payload = dict(document)
    declared = payload.pop(CONTENT_SHA256_KEY)
    if not isinstance(declared, str) or len(declared) != 64:
        raise PersistenceError(
            f"document.{CONTENT_SHA256_KEY}: ожидается SHA-256 hexdigest; "
            f"получено {declared!r}")
    actual = _payload_sha256(payload)
    if actual != declared:
        raise PersistenceError(
            "document: content_sha256 НЕ СОВПАДАЕТ с фактическим "
            f"содержимым: заявлено {declared}, вычислено {actual}; "
            "документ повреждён или изменён задним числом — загрузка "
            "отклонена (fail-closed)")
    return declared


def _payload_sha256(payload: Mapping[str, Any]) -> str:
    import hashlib
    return hashlib.sha256(
        canonical_json(payload).encode("utf-8")).hexdigest()


def write_document_once(document: Mapping[str, Any],
                        directory: str, filename: str) -> str:
    """Write-once запись канонического JSON в СУЩЕСТВУЮЩИЙ каталог.

    Fail-closed (прецедент sidecar G.2):
      * каталог обязан существовать;
      * перезапись существующего файла ЗАПРЕЩЕНА;
      * запись атомарна (tempfile в том же каталоге + os.replace).
    Возвращает путь к файлу. Файл содержит canonical JSON + '\\n'.
    """
    if not isinstance(directory, str) or not directory.strip():
        raise PersistenceError(
            "directory: непустой путь к существующему каталогу требуется")
    if not os.path.isdir(directory):
        raise PersistenceError(
            f"directory {directory!r} не существует или не каталог "
            "(fail-closed: структура не создаётся молча)")
    if not isinstance(filename, str) or not filename or \
            "/" in filename or "\\" in filename or filename in (".", ".."):
        raise PersistenceError(
            f"filename {filename!r}: недопустимое имя файла")
    target = os.path.join(directory, filename)
    if os.path.exists(target):
        raise PersistenceError(
            f"файл {target!r} уже существует (перезапись артефактов "
            "запрещена: изменение задним числом не может быть скрыто)")
    text = canonical_json(document) + "\n"
    fd, tmp_path = tempfile.mkstemp(prefix=f".{filename}.",
                                    suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except OSError as exc:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass
        raise PersistenceError(
            f"запись {target!r} не удалась: {exc}") from exc
    return target


def load_json_file(path: str) -> dict:
    """Чтение JSON-файла с проверкой структуры (только dict).

    Читается РОВНО файл по явно переданному пути; окружение и
    переменные не читаются.
    """
    if not isinstance(path, str) or not path:
        raise PersistenceError("path: непустой путь требуется")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise PersistenceError(
            f"чтение {path!r} не удалось: {exc}") from exc
    if not isinstance(data, dict):
        raise PersistenceError(
            f"{path!r}: верхний уровень документа должен быть объектом "
            f"JSON; получено {type(data).__name__}")
    return data

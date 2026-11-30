# strategy_definitions/store.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Хранилище определений стратегий (в памяти процесса).
#
# ПРАВИЛА:
#   * регистрация ЯВНАЯ (никакого автосканирования — прецедент Stage A);
#   * дубликат (strategy_id, strategy_version) — ошибка (тихая замена
#     definition запрещена: изменение логики = новая версия);
#   * файловая сохранность — через validators.persistence (write-once +
#     content_sha256); store сам файлы не сканирует.

from __future__ import annotations

from typing import Any, Mapping, Optional, Tuple

from validators.errors import DefinitionError
from validators.persistence import (
    CONTENT_SHA256_KEY,
    load_json_file,
    stamp_document,
    verify_document_stamp,
    write_document_once,
)

from .model import DefinitionDocument


class DefinitionStore:
    """Явный реестр definition-документов по (strategy_id, version)."""

    def __init__(self) -> None:
        self._documents: "dict[tuple[str, str], DefinitionDocument]" = {}

    def register(self, document: DefinitionDocument, *,
                 replace: bool = False) -> None:
        """Явная регистрация definition. Дубликат — ошибка (fail-closed)."""
        if not isinstance(document, DefinitionDocument):
            raise DefinitionError(
                "definition store: ожидается DefinitionDocument; получено "
                f"{type(document).__name__}")
        key = (document.strategy_id, document.strategy_version)
        if key in self._documents and not replace:
            raise DefinitionError(
                f"{document.strategy_id}:{document.strategy_version}: "
                "definition уже зарегистрирован (тихая замена запрещена: "
                "изменение логики = НОВАЯ strategy_version)")
        self._documents[key] = document

    def register_from_mapping(self, mapping: Mapping[str, Any]) -> "DefinitionDocument":
        document = DefinitionDocument.from_mapping(mapping)
        self.register(document)
        return document

    def has(self, strategy_id: str, strategy_version: str) -> bool:
        return (strategy_id, strategy_version) in self._documents

    def get(self, strategy_id: str,
            strategy_version: str) -> Optional[DefinitionDocument]:
        return self._documents.get((strategy_id, strategy_version))

    def require(self, strategy_id: str,
                strategy_version: str) -> DefinitionDocument:
        document = self.get(strategy_id, strategy_version)
        if document is None:
            known = sorted(self._documents)
            raise DefinitionError(
                f"неизвестная стратегия или версия: {strategy_id!r}:"
                f"{strategy_version!r}; зарегистрированы: "
                + (", ".join(f"{s}:{v}" for s, v in known)
                   if known else "нет")
                + " (fail-closed: отсутствие корректного назначения не "
                "подменяется случайным выбором)")
        return document

    def versions_of(self, strategy_id: str) -> Tuple[str, ...]:
        return tuple(sorted(version for known_id, version in self._documents
                            if known_id == strategy_id))

    def count(self) -> int:
        return len(self._documents)


def save_definition(document: DefinitionDocument,
                    directory: str) -> str:
    """Write-once сохранение definition с content_sha256 (ТЗ §16:
    примеры конфигураций; прецедент H.1 §1 switching design)."""
    stamped = stamp_document(document.as_dict())
    filename = (f"{document.strategy_id}.{document.strategy_version}"
                ".definition.json")
    return write_document_once(stamped, directory, filename)


def load_definition_file(path: str) -> "DefinitionDocument":
    """Загрузка definition с проверкой content_sha256 (fail-closed).

    Штамп целостности проверяется и отделяется: document-словарь без
    него передаётся строгому парсеру definition.
    """
    data = load_json_file(path)
    verify_document_stamp(data)
    data.pop(CONTENT_SHA256_KEY, None)
    return DefinitionDocument.from_mapping(data)

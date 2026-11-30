# validators/materiality.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Граница МАТЕРИАЛЬНОСТИ definition-документа.
#
# ТЗ H.2 §7: «Изменение Definition, версии блока или материальной части
# контракта должно отражаться в идентичности». ТЗ H.2 §9: метаданные
# отображения (display_name, description параметра, category,
# simple_visible, advanced_visible, display_order, unit, help_text) —
# это ТОЛЬКО презентационный слой, они НЕ меняют логику стратегии.
#
# ПРАВИЛО ГРАНИЦЫ (единый источник истины для hashing и тестов):
#   definition_sha256 вычисляется по canonical_json документа БЕЗ
#   ключа верхнего уровня "display_metadata".
#   Всё остальное содержимое definition — МАТЕРИАЛЬНОЕ: любое изменение
#   (блоки, логика, объявления параметров, constraints, data_requirements,
#   name, description, family, версии) меняет definition_sha256.
#
# Это НЕ «тихое игнорирование»: display_metadata валидируется структурно
# (см. strategy_definitions.validate), но сознательно исключён из
# идентичности логики. Свойство проверено тестами в обе стороны:
#   * изменение display_metadata -> definition_sha256 НЕ меняется;
#   * изменение любого материального поля -> definition_sha256 меняется.

from __future__ import annotations

from typing import Any, Mapping

from .canonical import canonical_sha256
from .errors import DefinitionError

# Ключ definition-документа, содержащий ТОЛЬКО презентационные метаданные.
DISPLAY_METADATA_KEY = "display_metadata"

# Канонический набор полей метаданных отображения одного параметра
# (ТЗ H.2 §9). Ровно этот набор; неизвестные поля запрещены.
DISPLAY_FIELD_KEYS = frozenset({
    "display_name",
    "description",
    "category",
    "simple_visible",
    "advanced_visible",
    "display_order",
    "unit",
    "help_text",
})


def material_definition_payload(document: Mapping[str, Any]) -> dict:
    """Материальная часть definition-документа (копия без display_metadata).

    Исходное отображение не изменяется.
    """
    if not isinstance(document, Mapping):
        raise DefinitionError(
            "definition document: ожидается отображение; получено "
            f"{type(document).__name__}")
    payload = dict(document)
    payload.pop(DISPLAY_METADATA_KEY, None)
    return payload


def definition_sha256(document: Mapping[str, Any]) -> str:
    """Детерминированный hash МАТЕРИАЛЬНОЙ части definition."""
    return canonical_sha256(material_definition_payload(document))

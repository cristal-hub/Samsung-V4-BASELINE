# validators/canonical.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Детерминированная канонизация и хеширование документов.
#
# КОНВЕНЦИЯ (единственная, повторяет принятые Stage E / G.2):
#   canonical_json = json.dumps(payload, sort_keys=True,
#                               separators=(",", ":"), ensure_ascii=True,
#                               allow_nan=False)
# Прецедент: historical_engine/models.py::canonical_json (Stage E,
# переиспользован G.2 в identity_sidecar.py) — байтовое равенство
# проверяется тестом (test_h_determinism.py, parity при доступности
# historical_engine).
#
# ГАРАНТИИ (ТЗ H.2 §10):
#   * детерминированная сериализация: одинаковые данные -> одинаковый
#     текст при любом порядке ключей входного dict;
#   * NaN/Infinity и не-JSON типы (set, datetime, объекты) отклоняются;
#   * хеши НЕ зависят от системного времени, окружения и путей.

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping

from .errors import H2Error


class CanonicalizationError(H2Error):
    """Значение не может быть детерминированно сериализовано."""


def validate_json_value(value: Any, where: str = "value") -> None:
    """Проверка, что значение является безопасным JSON-значением.

    Разрешены: None, bool, int, float (конечные), str и вложенные
    dict/list из таких значений. Запрещены: NaN/Infinity, set, bytes,
    tuple-объекты вне list, произвольные объекты, циклические ссылки.
    Кортежи нормализуются в списки (JSON-семантика).
    """
    if value is None or isinstance(value, (bool, str)):
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CanonicalizationError(
                f"{where}: NaN/Infinity запрещены в документах H.2 "
                "(детерминированная сериализация невозможна)")
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            validate_json_value(item, f"{where}[{index}]")
        return
    if isinstance(value, Mapping):
        seen_keys = set()
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalizationError(
                    f"{where}: ключи отображения должны быть строками; "
                    f"получено {type(key).__name__}")
            if key in seen_keys:
                raise CanonicalizationError(
                    f"{where}: дубликат ключа {key!r} в отображении")
            seen_keys.add(key)
            validate_json_value(item, f"{where}.{key}")
        return
    raise CanonicalizationError(
        f"{where}: недопустимый тип {type(value).__name__} — документ "
        "должен состоять только из JSON-значений (str/int/float/bool/"
        "None/list/dict)")


def canonical_json(payload: Any) -> str:
    """Канонический JSON-текст (конвенция Stage E/G.2, см. модуль).

    Вход проверяется validate_json_value: не-JSON типы и NaN/Infinity
    отклоняются (fail-closed), а не «тихо сериализуются».
    """
    validate_json_value(payload, "payload")
    try:
        return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError) as exc:  # защита от нестандартных значений
        raise CanonicalizationError(
            f"каноническая сериализация не удалась: {exc}") from exc


def canonical_sha256(payload: Any) -> str:
    """SHA-256 hexdigest канонического JSON-текста (детерминированный)."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()

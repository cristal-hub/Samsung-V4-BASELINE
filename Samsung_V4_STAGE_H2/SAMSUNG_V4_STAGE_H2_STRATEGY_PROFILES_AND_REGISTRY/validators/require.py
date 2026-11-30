# validators/require.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Примитивы строгой структурной проверки полей документов.
#
# Прецедент: candidate/research/validation.py (Stage G.2) и
# strategy_profiles/validation.py (Stage G). Отличие от Stage G.2:
# собственный слой H.2 НЕ дублирует домены Stage A — типы и диапазоны
# параметров стратегий валидируются ТОЛЬКО через публичный API Stage A
# (compat.stage_a_bridge); здесь — только структура документов.

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .errors import H2Error


def require_str(value: Any, field: str, *,
                max_len: int = 4096,
                allow_empty: bool = False,
                error: type = H2Error) -> str:
    if not isinstance(value, str):
        raise error(f"{field}: ожидается строка; получено "
                    f"{type(value).__name__}")
    if not allow_empty and not value.strip():
        raise error(f"{field}: непустая строка требуется")
    if len(value) > max_len:
        raise error(f"{field}: длина {len(value)} превышает максимум "
                    f"{max_len}")
    return value


def require_bool(value: Any, field: str, *,
                 error: type = H2Error) -> bool:
    if not isinstance(value, bool):
        raise error(f"{field}: ожидается bool (true/false); получено "
                    f"{type(value).__name__} — подмена bool числом "
                    "запрещена")
    return value


def require_int(value: Any, field: str, *,
                minimum: Any = None,
                maximum: Any = None,
                error: type = H2Error) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise error(f"{field}: ожидается int (bool запрещён); получено "
                    f"{type(value).__name__}")
    if minimum is not None and value < minimum:
        raise error(f"{field}: значение {value} меньше минимума "
                    f"{minimum}")
    if maximum is not None and value > maximum:
        raise error(f"{field}: значение {value} больше максимума "
                    f"{maximum}")
    return value


def require_mapping(value: Any, field: str, *,
                    error: type = H2Error) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise error(f"{field}: ожидается отображение (dict); получено "
                    f"{type(value).__name__}")
    return value


def require_str_list(value: Any, field: str, *,
                     min_len: int = 0,
                     max_len: int = 64,
                     max_item_len: int = 256,
                     error: type = H2Error) -> "list[str]":
    if not isinstance(value, list):
        raise error(f"{field}: ожидается список строк; получено "
                    f"{type(value).__name__}")
    if len(value) < min_len:
        raise error(f"{field}: список содержит {len(value)} элементов, "
                    f"минимум {min_len}")
    if len(value) > max_len:
        raise error(f"{field}: список содержит {len(value)} элементов, "
                    f"максимум {max_len}")
    result: "list[str]" = []
    for index, item in enumerate(value):
        result.append(require_str(item, f"{field}[{index}]",
                                  max_len=max_item_len, error=error))
    return result


def check_unknown_keys(provided: Any, known: "set[str]", field: str, *,
                       error: type = H2Error) -> None:
    """Неизвестные ключи запрещены (ТЗ H.2 §4: неизвестные поля не
    игнорируются молча)."""
    mapping = require_mapping(provided, field, error=error)
    unknown = sorted(set(mapping.keys()) - known)
    if unknown:
        raise error(
            f"{field}: неизвестные ключи (типографика и сторонние поля "
            f"запрещены, fail-closed): {', '.join(unknown)}")


def require_known_keys_present(mapping: Mapping[str, Any],
                               required: "set[str]", field: str, *,
                               error: type = H2Error) -> None:
    missing = sorted(required - set(mapping.keys()))
    if missing:
        raise error(f"{field}: отсутствуют обязательные ключи: "
                    f"{', '.join(missing)}")


def require_finite_number(value: Any, field: str, *,
                          error: type = H2Error) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise error(f"{field}: ожидается число (bool запрещён); получено "
                    f"{type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise error(f"{field}: NaN/Infinity запрещены")
    return result


def require_no_duplicates(items: Sequence[str], field: str, *,
                          error: type = H2Error) -> None:
    seen = set()
    for item in items:
        if item in seen:
            raise error(f"{field}: дубликат {item!r} запрещён")
        seen.add(item)

# research/validation.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.2.
# RESEARCH RUN ADAPTER & HISTORICAL PIPELINE INTEGRATION.
#
# Общие fail-closed примитивы слоя исследования Stage G.2:
#   * иерархия контролируемых исключений ResearchError;
#   * строгие валидаторы типов/значений полей ResearchRunSpec.
#
# ПРИНЦИПЫ (ТЗ Stage G.2 §5, §3):
#   * fail-closed: ЛЮБОЕ нарушение — контролируемое исключение; частично
#     валидные объекты не создаются и не возвращаются;
#   * никаких значений по умолчанию, неявно меняющих поведение прогона;
#   * никаких скрытых каналов (окружение, файлы, сеть) — только явные
#     аргументы;
#   * ЗАПРЕЩЁННЫЕ РЕШЕНИЯ (ТЗ §12): ни оптимизации, ни новых фильтров,
#     ни торговой логики — этот слой только ВАЛИДИРУЕТ и ОТКАЗЫВАЕТ.
#
# Зависимости: только стандартная библиотека Python 3.11.6 (ТЗ §11).
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

from __future__ import annotations

import math
import re
from typing import Any, Optional


class ResearchError(Exception):
    """Базовое исключение слоя исследования Stage G.2 (fail-closed)."""


class ResearchSpecError(ResearchError):
    """ResearchRunSpec структурно невалиден (тип/значение/полнота)."""


class ResearchCompatibilityError(ResearchError):
    """Spec противоречит разрешённому профилю Stage G, конфигурации
    Stage A или конфигурации фида Stage E. Скрытая подмена одного
    источника другим ЗАПРЕЩЕНА — прогон не запускается."""


class ResearchSidecarError(ResearchError):
    """Identity sidecar не может быть создан или записан."""


# SHA-256 hexdigest (нижний регистр, ровно 64 hex-символа).
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# Максимальная длина строк идентичности (защита от мусора в sidecar).
_MAX_ID_LEN = 128

# Строки идентичности не должны содержать управляющие символы.
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def require_str(value: Any, name: str, *,
                allow_empty: bool = False,
                max_len: int = _MAX_ID_LEN) -> str:
    """Непустая строка без управляющих символов (fail-closed)."""
    if isinstance(value, bool) or not isinstance(value, str):
        raise ResearchSpecError(
            f"{name}: требуется строка; получено {type(value).__name__}")
    if not allow_empty and not value.strip():
        raise ResearchSpecError(f"{name}: пустая строка запрещена")
    if len(value) > max_len:
        raise ResearchSpecError(
            f"{name}: длина {len(value)} превышает максимум {max_len}")
    if _CONTROL_CHARS_RE.search(value):
        raise ResearchSpecError(
            f"{name}: управляющие символы запрещены")
    return value


def require_positive_number(value: Any, name: str) -> float:
    """Конечное число > 0 (bool запрещён) -> float."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ResearchSpecError(
            f"{name}: требуется число (bool запрещён); получено "
            f"{type(value).__name__}")
    result = float(value)
    if not math.isfinite(result) or result <= 0.0:
        raise ResearchSpecError(
            f"{name}: требуется конечное значение > 0; получено {value!r}")
    return result


def require_positive_int(value: Any, name: str) -> int:
    """Целое > 0 (bool запрещён)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ResearchSpecError(
            f"{name}: требуется int (bool запрещён); получено "
            f"{type(value).__name__}")
    if value <= 0:
        raise ResearchSpecError(
            f"{name}: требуется значение > 0; получено {value!r}")
    return value


def require_one_of(value: Any, name: str, allowed: tuple) -> str:
    """Строка из явного перечня допустимых значений (без умолчаний)."""
    require_str(value, name)
    if value not in allowed:
        raise ResearchSpecError(
            f"{name}: допустимы только {', '.join(allowed)}; "
            f"получено {value!r}")
    return value


def require_optional_sha256(value: Any, name: str) -> Optional[str]:
    """None или SHA-256 hexdigest (нижний регистр, 64 hex)."""
    if value is None:
        return None
    require_str(value, name, max_len=64)
    if not SHA256_RE.match(value):
        raise ResearchSpecError(
            f"{name}: требуется SHA-256 hexdigest (64 hex, нижний регистр) "
            f"или None; получено {value!r}")
    return value

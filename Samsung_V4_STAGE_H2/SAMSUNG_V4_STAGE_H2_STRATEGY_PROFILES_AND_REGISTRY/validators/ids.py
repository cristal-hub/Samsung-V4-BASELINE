# validators/ids.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Правила идентификаторов и версий (fail-closed, без умолчаний).
#
# РЕШЕНИЯ ФОРМАТА (зафиксированы в документах Stage H.2):
#   * strategy_id / profile_id / block_id / instance_id / family /
#     condition_id / group_id — snake_case: ^[a-z][a-z0-9_]{2,63}$;
#   * version — строгий SemVer из трёх чисел: ^[0-9]+\.[0-9]+\.[0-9]+$
#     (профиль обязан соответствовать КОНКРЕТНОЙ версии стратегии —
#     ТЗ H.2 §5; соответствие «по префиксу» запрещено);
#   * имя параметра блока — простой snake_case без точек;
#   * имя параметра стратегии (union): либо имя параметра уровня
#     definition (без точек), либо ссылка на параметр экземпляра блока
#     "<instance_id>.<param>" (ровно одна точка);
#   * метка времени метаданных — ISO-8601 UTC с суффиксом "Z".

from __future__ import annotations

import re
from typing import Optional

from .errors import H2Error

# snake_case идентификаторы (минимум 3 символа).
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,63}$")

# Имя параметра блока (без точек): 1..63 символа.
BLOCK_PARAM_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

# Имя параметра стратегии в union-наборе.
STRATEGY_PARAM_NAME_PATTERN = re.compile(
    r"^[a-z][a-z0-9_]{0,63}(\.[a-z][a-z0-9_]{0,63}){0,1}$")

# Строгий SemVer из трёх компонентов.
SEMVER_PATTERN = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")

# Версия каталога/схемы/контракта: строчный составной идентификатор.
CATALOG_VERSION_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,63}$")

# ISO-8601 UTC с "Z".
ISO_UTC_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")


def require_id(value: object, field: str, *,
               error: type = H2Error) -> str:
    """Непустой snake_case идентификатор."""
    if not isinstance(value, str) or not ID_PATTERN.match(value):
        raise error(
            f"{field}: ожидается snake_case идентификатор "
            "^[a-z][a-z0-9_]{2,63}$; получено "
            f"{value!r}")
    return value


def require_block_param_name(value: object, field: str, *,
                             error: type = H2Error) -> str:
    if not isinstance(value, str) or \
            not BLOCK_PARAM_NAME_PATTERN.match(value):
        raise error(
            f"{field}: имя параметра блока должно быть snake_case без "
            f"точек (^[a-z][a-z0-9_]{{0,63}}$); получено {value!r}")
    return value


def require_strategy_param_name(value: object, field: str, *,
                                error: type = H2Error) -> str:
    if not isinstance(value, str) or \
            not STRATEGY_PARAM_NAME_PATTERN.match(value):
        raise error(
            f"{field}: имя параметра стратегии должно быть snake_case "
            f"без точек либо '<instance_id>.<param>'; получено {value!r}")
    return value


def require_semver(value: object, field: str, *,
                   error: type = H2Error) -> str:
    if not isinstance(value, str) or not SEMVER_PATTERN.match(value):
        raise error(
            f"{field}: ожидается строгая SemVer-версия "
            f"'MAJOR.MINOR.PATCH'; получено {value!r}")
    return value


def require_catalog_version(value: object, field: str, *,
                            error: type = H2Error) -> str:
    if not isinstance(value, str) or \
            not CATALOG_VERSION_PATTERN.match(value):
        raise error(
            f"{field}: ожидается составной строчный идентификатор версии "
            f"^[a-z0-9][a-z0-9_.-]{{2,63}}$; получено {value!r}")
    return value


def require_iso_utc(value: object, field: str, *,
                    error: type = H2Error) -> str:
    """ISO-8601 UTC-метка (формат И parses). Появляется ТОЛЬКО в
    метаданных; в хеши идентичности не входит (ТЗ H.2 §10)."""
    import datetime
    if not isinstance(value, str) or not ISO_UTC_PATTERN.match(value):
        raise error(
            f"{field}: ожидается ISO-8601 UTC метка с суффиксом 'Z' "
            f"(например 2026-11-30T00:00:00Z); получено {value!r}")
    try:
        datetime.datetime.strptime(
            value.split(".")[0].rstrip("Z"), "%Y-%m-%dT%H:%M:%S")
    except ValueError as exc:
        raise error(f"{field}: некорректная дата/время ({value!r}): "
                    f"{exc}") from exc
    return value


def split_strategy_param_name(name: str) -> Optional[tuple]:
    """Разбор union-имени параметра.

    Возвращает None для имени уровня definition; (instance_id, param)
    для ссылки вида '<instance_id>.<param>'.
    """
    if "." not in name:
        return None
    instance_id, param_name = name.split(".", 1)
    if not ID_PATTERN.match(instance_id) or \
            not BLOCK_PARAM_NAME_PATTERN.match(param_name):
        raise H2Error(
            f"имя параметра {name!r} не соответствует форме "
            "'<instance_id>.<param>'")
    return (instance_id, param_name)

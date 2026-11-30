# validators/immutability.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.1 (DEEP IMMUTABILITY).
#
# НАЗНАЧЕНИЕ:
#   Единая минимальная утилита рекурсивной (глубокой) неизменяемости для
#   объектов H.2, у которых заявлена иммутабельность. Стадия H.2 защищала
#   ТОЛЬКО внешний словарь (types.MappingProxyType(dict(value))) — вложенные
#   dict/list оставались изменяемыми (подтверждено аудитом H.2.1 и тестами
#   D1/D2/D3). Эта утилита закрывает отверстие.
#
#   Это НЕ framework: две чистые функции + один тип ошибки. Никаких
#   реестров, метаклассов, динамических прокси-обёрток и кодогенерации.
#
# ГАРАНТИИ:
#   * deep_freeze(x) возвращает структуру, в которой каждый mapping —
#     types.MappingProxyType, каждый JSON-массив — FrozenList (tuple-
#     подкласс, сравнимый со списком/кортежем того же содержимого —
#     прецедент Stage A.2.1 ImmutableList), каждый кортеж — tuple;
#     попытка записи в ЛЮБОЙ уровень вложенности вызывает
#     TypeError/AttributeError;
#   * исходное отображение после deep_freeze можно менять — защищённая
#     структура содержит НОВЫЕ контейнеры (значения-скаляры разделяются —
#     они неизменяемы по своей природе: str/int/float/bool/None);
#   * не-JSON типы (set, bytes, datetime, произвольные объекты) и
#     циклические ссылки отклоняются ДО заморозки (fail-closed,
#     ImmutabilityError; никаких «тихих» преобразований);
#   * jsonable_copy(x) — обратная операция для as_dict(): возвращает
#     НЕЗАВИСИМУЮ глубокую копию из ОБЫЧНЫХ JSON-совместимых структур
#     (dict/list); внутренние специальные типы (mappingproxy/tuple/
#     FrozenList) в результат НЕ попадают — сериализованный документ чист;
#   * canonical_json(jsonable_copy(frozen)) совпадает с canonical_json
#     исходных данных — хеши (definition_sha256, passport_sha256,
#     profile_hash, config_hash, catalog_sha256) остаются стабильными
#     (проверено якорными тестами D4 с золотыми константами H.2).
#
# СОВМЕСТИМОСТЬ НАБЛЮДАЕМЫХ ТИПОВ (ТЗ H.2.1 §9: смысл полей не меняется):
#   JSON-массивы после заморозки представлены FrozenList. Это сохраняет
#   равенства вида frozen_list == [] и frozen_list == [1, 2] истинными,
#   поэтому существующие потребители (включая исходные тесты H.2,
#   сравнивающие passport.payload["supported_engines"] == []) работают
#   без изменений. FrozenList — НЕИЗМЕНЯЕМЫЙ tuple-подкласс (сравнение
#   по содержимому со list/tuple, tuple-хеш, picklable) — тот же паттерн,
#   что принят в Stage A.2.1 (candidate/strategy_api.py::ImmutableList).
#
# БЕЗОПАСНОСТЬ:
#   * только stdlib; никаких сетевых/файловых/брокерских операций;
#   * никаких чтений окружения; никакой рефлексии над чужими объектами.

from __future__ import annotations

import math
import types
from typing import Any, Mapping

from .errors import H2Error


class ImmutabilityError(H2Error):
    """Значение не может быть рекурсивно заморожено (не-JSON тип, цикл)."""


# Скалярные JSON-значения (не требуют защиты).
_SCALAR_TYPES = (str, bool, int, float)


class FrozenList(tuple):
    """Неизменяемый JSON-массив (tuple-подкласс, паттерн ImmutableList
    Stage A.2.1).

    tuple гарантирует неизменяемость на C-уровне; переопределено только
    сравнение: FrozenList == list/tuple того же содержимого (сравнение
    согласованным образом распространяется на ==/!= и member-тесты).
    Внутри документов H.2 массивы JSON после заморозки представлены
    именно этим типом, поэтому потребители, ожидающие «список», не
    видят разницы до попытки записи (запись отклоняется).
    """

    __slots__ = ()

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, (list, tuple)):
            return tuple(self) == tuple(other)
        return NotImplemented

    def __ne__(self, other: Any) -> bool:
        result = self.__eq__(other)
        if result is NotImplemented:
            return result
        return not result

    __hash__ = tuple.__hash__

    def __reduce__(self):
        # Поддержка pickle/copy.deepcopy (как ImmutableList Stage A).
        return (FrozenList, (tuple(self),))


def _validate_value(value: Any, where: str,
                    ancestors: "set[int]") -> None:
    """Проверка JSON-безопасности с защитой от циклов (по предкам).

    Допустимы: None, bool, int, float (конечные), str, list, tuple,
    Mapping со строковыми ключами. Всё остальное — ImmutabilityError.
    Цикл (контейнер является собственным предком) — ImmutabilityError.
    """
    if value is None:
        return
    if isinstance(value, _SCALAR_TYPES):
        if isinstance(value, float) and not math.isfinite(value):
            raise ImmutabilityError(
                f"{where}: NaN/Infinity запрещены в документах H.2 "
                "(детерминированная сериализация невозможна)")
        return
    if isinstance(value, (list, tuple)):
        if id(value) in ancestors:
            raise ImmutabilityError(
                f"{where}: циклическая ссылка обнаружена — freezing "
                "невозможен (fail-closed)")
        ancestors.add(id(value))
        for index, item in enumerate(value):
            _validate_value(item, f"{where}[{index}]", ancestors)
        ancestors.discard(id(value))
        return
    if isinstance(value, Mapping):
        if id(value) in ancestors:
            raise ImmutabilityError(
                f"{where}: циклическая ссылка обнаружена — freezing "
                "невозможен (fail-closed)")
        ancestors.add(id(value))
        for key, item in value.items():
            if not isinstance(key, str):
                raise ImmutabilityError(
                    f"{where}: ключи отображения должны быть строками; "
                    f"получено {type(key).__name__}")
            _validate_value(item, f"{where}.{key}", ancestors)
        ancestors.discard(id(value))
        return
    raise ImmutabilityError(
        f"{where}: недопустимый тип {type(value).__name__} — deep_freeze "
        "принимает только JSON-значения (str/int/float/bool/None/list/"
        "tuple/dict)")


def _freeze(value: Any) -> Any:
    """Рекурсивная заморозка ВАЛИДИРОВАННОГО значения (без повторных
    проверок типов: внутренняя функция после _validate_value).

    dict/Mapping -> mappingproxy; list -> FrozenList; tuple -> tuple
    (сохраняет тип входа); скаляры — без изменений.
    """
    if isinstance(value, Mapping):
        return types.MappingProxyType(
            {key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return FrozenList(_freeze(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze(item) for item in value)
    return value


def deep_freeze(value: Any) -> Any:
    """Рекурсивно неизменяемая копия отображения/последовательности.

    Правила:
      * dict/Mapping          -> types.MappingProxyType (НОВЫЙ словарь);
      * list/tuple            -> tuple (НОВЫЙ кортеж, рекурсивно);
      * str/bool/int/float/None -> без изменений (неизменяемы);
      * всё остальное         -> ImmutabilityError (fail-closed).

    Контейнеры всегда пересоздаются: изменение исходного отображения
    после deep_freeze не влияет на замороженный результат.
    """
    _validate_value(value, "value", set())
    return _freeze(value)


def jsonable_copy(value: Any) -> Any:
    """Независимая глубокая копия из ОБЫЧНЫХ JSON-совместимых структур.

    Mapping -> dict (обычный), list/tuple -> list (обычный список),
    скаляры -> без изменений. Используется всеми as_dict()/identity-
    payload-методами H.2.1: изменение результата НИКОГДА не влияет на
    исходный объект, а внутренние представления (mappingproxy/tuple) не
    попадают в сериализованный документ.

    Вызов допустим только для структур, ранее прошедших deep_freeze
    (или проверенных validate_json_value): типы здесь не перепроверяются.
    """
    if isinstance(value, Mapping):
        return {key: jsonable_copy(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable_copy(item) for item in value]
    return value

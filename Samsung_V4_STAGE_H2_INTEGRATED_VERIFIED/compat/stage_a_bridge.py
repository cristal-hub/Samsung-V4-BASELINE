# compat/stage_a_bridge.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# МОСТ К ПУБЛИЧНОМУ API STAGE A (strategy_api.py, принят в A.2.1 и
# не изменялся вплоть до Stage D; хеш стабильный, см. anchors).
#
# НАЗНАЧЕНИЕ (ТЗ H.2 §5):
#   Stage H.2 использует СУЩЕСТВУЮЩИЙ ParamSpec Stage A через его
#   публичный API. Вторая несовместимая система описания параметров
#   НЕ создаётся: типы, домены, обязательность, неизвестные ключи,
#   NaN/Infinity и config_hash — ВСЁ делегируется принятому коду:
#       ParamSpec / ParamType
#       validate_params_against_specs
#       normalize_params_by_specs
#       compute_config_hash
#       StrategyConfig
#
# FAIL-CLOSED (ТЗ H.2 §2: «Если существующий публичный API не позволяет
# ... — зафиксировать BLOCKER. Не обходить ограничения через копирование
# старой реализации»):
#   1. strategy_api.py загружается ТОЛЬКО из детерминированного списка
#      расположений (см. SEARCH layouts ниже); никакого автоскана диска.
#   2. Файл проверяется по SHA-256 ПРИНЯТОГО состояния
#      (94330280e6c64c84aad8c75f1c4bd2099624b8b477e4e7682646ad266b33d3ee —
#      идентичен в снимках Stage A.2.1 / B.1 / C.1 / D). Изменённый файл
#      -> BridgeError: владелец обязан ЯВНО перепривязать anchor в
#      H.2 (прецедент: BASELINE_AND_G2_ANCHOR_CORRECTION.md §5 —
#      «добавление якоря = новая строка, изменение существующего
#      SHA запрещено»).
#   3. Если файл не найден — BridgeError с инструкцией; НИКАКОГО
#      fallback-валидатора у H.2 НЕТ.
#
# БЕЗОПАСНОСТЬ:
#   * только stdlib; чтение одного явно найденного файла;
#   * никаких переменных окружения, сети, брокера и .env;
#   * exec/eval/compile не используются; загрузка модуля —
#     importlib.util.spec_from_file_location по проверенному пути.

from __future__ import annotations

import hashlib
import importlib.util
import inspect
import os
import sys
import types
from typing import Any, Mapping, Sequence

from validators.errors import BridgeError

# --- Принятый якорь публичного API Stage A ---------------------------------

# SHA-256 файла candidate/strategy_api.py в ПРИНЯТОМ состоянии:
# снимки Samsung_V4_STAGE_A_2_1 / B_1 / C_1 / D побитово идентичны.
ACCEPTED_STRATEGY_API_SHA256 = (
    "94330280e6c64c84aad8c75f1c4bd2099624b8b477e4e7682646ad266b33d3ee")

# Имя модуля при загрузке.
_STRATEGY_API_MODULE_NAME = "strategy_api"

# Детерминированные относительные расположения (проверяются от каждого
# корня-предка, ближайший корень первым):
#   1. candidate/strategy_api.py            — каноническая сборка
#      candidate в корне репозитория (рабочее состояние сумм пакетов);
#   2. Samsung_V4_STAGE_A_2_1/candidate/... — раскладка GitHub-дерева
#      (принятые пакеты этапов лежат рядом, У6 H.1);
#   3. Samsung_V4_STAGE_B_1 / C_1 / D — более поздние снимки того же
#      файла (хеш идентичен, дублируют проверку якоря).
_STAGE_PACKAGE_DIRS = (
    "Samsung_V4_STAGE_A_2_1",
    "Samsung_V4_STAGE_B_1",
    "Samsung_V4_STAGE_C_1",
    "Samsung_V4_STAGE_D",
)
_MAX_ANCESTORS = 8

# Публичный API, REQUIRED от strategy_api (проверяется при загрузке).
_REQUIRED_STAGE_API_SYMBOLS = (
    "ParamSpec",
    "ParamType",
    "StrategyConfig",
    "StrategyConfigError",
    "StrategyContractError",
    "validate_params_against_specs",
    "normalize_params_by_specs",
    "compute_config_hash",
    "validate_config_hash_format",
)

_cached_module: "types.ModuleType | None" = None
_cached_path: "str | None" = None


def sha256_of_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def candidate_search_paths(explicit_root: "str | None" = None) -> "list[str]":
    """Детерминированный список кандидатов-путей strategy_api.py.

    explicit_root — ЯВНЫЙ корень (только программная передача; окружение
    и переменные НЕ читаются). Без него корни — цепочка предков каталога
    compat/ (до _MAX_ANCESTORS уровней вверх).
    """
    if explicit_root is not None:
        roots = [os.path.abspath(explicit_root)]
    else:
        here = os.path.dirname(os.path.abspath(__file__))
        roots = []
        current = here
        for _ in range(_MAX_ANCESTORS):
            parent = os.path.dirname(current)
            if parent == current:
                break
            roots.append(parent)
            current = parent
    candidates: "list[str]" = []
    for root in roots:
        candidates.append(
            os.path.join(root, "candidate", "strategy_api.py"))
        for stage_dir in _STAGE_PACKAGE_DIRS:
            candidates.append(
                os.path.join(root, stage_dir, "candidate",
                             "strategy_api.py"))
    return candidates


def locate_accepted_strategy_api(
        explicit_root: "str | None" = None) -> str:
    """Поиск + SHA-проверка принятого strategy_api.py (fail-closed)."""
    tried = candidate_search_paths(explicit_root)
    for path in tried:
        if os.path.isfile(path):
            found = sha256_of_file(path)
            if found != ACCEPTED_STRATEGY_API_SHA256:
                raise BridgeError(
                    "strategy_api.py найден, но его SHA-256 НЕ равен "
                    f"принятому якорю Stage A: ожидалось "
                    f"{ACCEPTED_STRATEGY_API_SHA256}, найдено {found} "
                    f"({path}). Работа с изменённым принятым API "
                    "запрещена: перепривязка якоря — ЯВНОЕ решение "
                    "владельца (новая строка anchor-таблицы H.2), "
                    "никакой автоматической accept-замены не существует")
            return path
    raise BridgeError(
        "принятый candidate/strategy_api.py (Stage A) не найден. "
        "Проверенные пути:\n  - "
        + "\n  - ".join(tried)
        + "\nStage H.2 валидирует параметры ТОЛЬКО через публичный API "
        "Stage A: разместите пакет H.2 в корне репозитория рядом с "
        "candidate/ (или рядом с принятой папкой Samsung_V4_STAGE_A_2_1/), "
        "либо передайте explicit_root программно. Fallback-валидатора "
        "у Stage H.2 НЕТ (fail-closed, ТЗ §2/§5)")


def _load_module(path: str) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(
        _STRATEGY_API_MODULE_NAME, path)
    if spec is None or spec.loader is None:
        raise BridgeError(
            f"strategy_api.py ({path}): загрузчик недоступен")
    module = importlib.util.module_from_spec(spec)
    # Изоляция: модуль загружается под собственным именем; sys.path
    # не изменяется, автоскана пакетов нет.
    sys.modules.setdefault(_STRATEGY_API_MODULE_NAME, module)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 — любая ошибка импорта = отказ
        raise BridgeError(
            f"strategy_api.py ({path}): импорт не удался: {exc}") from exc
    missing = [name for name in _REQUIRED_STAGE_API_SYMBOLS
               if not hasattr(module, name)]
    if missing:
        raise BridgeError(
            "strategy_api.py не предоставляет ожидаемый публичный API "
            f"Stage A; отсутствуют: {', '.join(missing)}")
    return module


def get_strategy_api(explicit_root: "str | None" = None) -> types.ModuleType:
    """Проверенный и закэшированный модуль strategy_api (Stage A)."""
    global _cached_module, _cached_path
    if _cached_module is None:
        path = locate_accepted_strategy_api(explicit_root)
        _cached_module = _load_module(path)
        _cached_path = path
    return _cached_module


def reset_bridge_cache() -> None:
    """Сброс кэша моста (для тестов изоляции загрузки)."""
    global _cached_module, _cached_path
    _cached_module = None
    _cached_path = None


def bridge_status() -> "dict[str, str | None]":
    """Диагностика моста без исключений (для отчётов)."""
    try:
        module = get_strategy_api()
        return {"status": "OK",
                "path": _cached_path,
                "sha256": ACCEPTED_STRATEGY_API_SHA256,
                "module_file": getattr(module, "__file__", None)}
    except BridgeError as exc:
        return {"status": "FAIL", "reason": str(exc), "path": None,
                "sha256": None, "module_file": None}


# --- Преобразования ParamSpec (dict <-> Stage A) ---------------------------
# Каноническая dict-форма ParamSpec в документах H.2 (совместима по
# составу полей с ParamSpec Stage A; НИКАКИХ новых полей домена не
# вводится — «вторая система описания параметров» запрещена ТЗ §5).

_SPEC_FIELDS = frozenset({
    "name", "param_type", "description", "required", "default",
    "minimum", "maximum", "exclusive_maximum",
})
_PARAM_TYPES = ("int", "float", "string", "bool")


def param_spec_from_dict(mapping: Mapping[str, Any], *,
                         strategy_api: "types.ModuleType | None" = None,
                         override_name: "str | None" = None):
    """Строгая сборка ParamSpec Stage A из dict-формы H.2.

    Неизвестные поля отклоняются (fail-closed); значения полей
    проверяются правилами Stage A (ParamType, домены, default).
    override_name — переименование для union-набора стратегии
    ('<instance_id>.<param>'); базовое имя в dict остаётся прежним.
    """
    api = strategy_api or get_strategy_api()
    if not isinstance(mapping, Mapping):
        raise BridgeError(
            "param spec: ожидается отображение; получено "
            f"{type(mapping).__name__}")
    unknown = sorted(set(mapping.keys()) - _SPEC_FIELDS)
    if unknown:
        raise BridgeError(
            "param spec: неизвестные поля (вторая система описания "
            f"параметров запрещена): {', '.join(unknown)}")
    if "name" not in mapping or "param_type" not in mapping:
        raise BridgeError(
            "param spec: обязательные поля 'name' и 'param_type' "
            "отсутствуют")
    name = mapping["name"]
    if not isinstance(name, str) or not name:
        raise BridgeError(f"param spec.name: ожидается непустая строка; "
                          f"получено {name!r}")
    param_type = mapping["param_type"]
    try:
        ptype = api.ParamType(param_type)
    except ValueError as exc:
        raise BridgeError(
            f"param spec {name!r}: неизвестный param_type "
            f"{param_type!r}; допустимо: "
            f"{', '.join(t.value for t in api.ParamType)}") from exc
    description = mapping.get("description", "")
    if not isinstance(description, str):
        raise BridgeError(
            f"param spec {name!r}.description: ожидается строка")
    required = mapping.get("required", True)
    if not isinstance(required, bool):
        raise BridgeError(
            f"param spec {name!r}.required: ожидается bool")
    default = mapping.get("default", None)
    minimum = mapping.get("minimum", None)
    maximum = mapping.get("maximum", None)
    exclusive_maximum = mapping.get("exclusive_maximum", False)
    if not isinstance(exclusive_maximum, bool):
        raise BridgeError(
            f"param spec {name!r}.exclusive_maximum: ожидается bool")
    for bound_name, bound in (("minimum", minimum), ("maximum", maximum)):
        if bound is None:
            continue
        if isinstance(bound, bool) or not isinstance(bound, (int, float)) \
                or not float(bound) == float(bound):
            raise BridgeError(
                f"param spec {name!r}.{bound_name}: ожидается конечное "
                "число или null")
    final_name = override_name if override_name is not None else name
    try:
        spec = api.ParamSpec(
            name=final_name,
            param_type=ptype,
            description=description,
            required=required,
            default=default,
            minimum=None if minimum is None else float(minimum),
            maximum=None if maximum is None else float(maximum),
            exclusive_maximum=exclusive_maximum,
        )
    except Exception as exc:  # ошибки Stage A при сборке — как есть
        raise BridgeError(
            f"param spec {name!r}: отклонён публичным API Stage A: "
            f"{exc}") from exc
    return spec


def param_specs_from_dicts(mappings: Sequence[Mapping[str, Any]], *,
                           strategy_api: "types.ModuleType | None" = None,
                           name_override: "str | None" = None) -> tuple:
    """Список dict-спецификаций -> кортеж ParamSpec Stage A.

    name_override применяется КО ВСЕМ спецификациям (используется при
    развёртывании спецификаций блока под конкретный instance_id).
    """
    api = strategy_api or get_strategy_api()
    if not isinstance(mappings, (list, tuple)):
        raise BridgeError(
            "param specs: ожидается список; получено "
            f"{type(mappings).__name__}")
    specs = []
    seen = set()
    for index, mapping in enumerate(mappings):
        spec = param_spec_from_dict(mapping, strategy_api=api,
                                    override_name=name_override)
        if spec.name in seen:
            raise BridgeError(
                f"param specs[{index}]: дубликат имени {spec.name!r} "
                "в наборе спецификаций")
        seen.add(spec.name)
        specs.append(spec)
    return tuple(specs)


def param_spec_to_dict(spec: Any) -> dict:
    """ParamSpec Stage A -> каноническая dict-форма H.2."""
    api = get_strategy_api()
    if not isinstance(spec, api.ParamSpec):
        raise BridgeError(
            f"param_spec_to_dict: ожидается strategy_api.ParamSpec; "
            f"получено {type(spec).__name__}")
    return {
        "name": spec.name,
        "param_type": spec.param_type.value,
        "description": spec.description,
        "required": bool(spec.required),
        "default": spec.default,
        "minimum": spec.minimum,
        "maximum": spec.maximum,
        "exclusive_maximum": bool(spec.exclusive_maximum),
    }


# --- Делегирование валидации/нормализации/identity -------------------------

def validate_params(specs: Sequence[Any],
                    params: Mapping[str, Any]) -> "list[str]":
    """Валидация параметров публичным API Stage A (fail-closed)."""
    api = get_strategy_api()
    errors = api.validate_params_against_specs(tuple(specs), params)
    if not isinstance(errors, list):
        raise BridgeError(
            "strategy_api.validate_params_against_specs вернул не список")
    return errors


def normalize_params(specs: Sequence[Any],
                     params: Mapping[str, Any]) -> dict:
    """Нормализация параметров публичным API Stage A.

    Вызывать ТОЛЬКО после успешного validate_params (прецедент Stage A).
    """
    api = get_strategy_api()
    try:
        return api.normalize_params_by_specs(tuple(specs), params)
    except api.StrategyConfigError as exc:
        raise BridgeError(
            f"нормализация параметров отклонена Stage A: {exc}") from exc


def compute_config_hash(strategy_id: str, strategy_version: str,
                        normalized_params: Mapping[str, Any]) -> str:
    """Стабильный config_hash — РОВНО Stage A compute_config_hash."""
    api = get_strategy_api()
    try:
        return api.compute_config_hash(
            strategy_id, strategy_version, normalized_params)
    except api.StrategyConfigError as exc:
        raise BridgeError(
            f"compute_config_hash отклонён Stage A: {exc}") from exc


def build_strategy_config(strategy_id: str, strategy_version: str,
                          normalized_params: Mapping[str, Any], *,
                          origin: str = "regression_harness",
                          metadata: "Mapping[str, Any] | None" = None):
    """Сборка StrategyConfig Stage A из нормализованных параметров.

    config_hash вычисляется Stage A и НЕ подменяется. origin: значение
    'regression_harness' (прецедент Stage A; вопрос происхождения
    пользовательских конфигураций — блокер B2 H.1, остаётся открытым:
    H.2 НЕ вводит новое значение origin).
    """
    api = get_strategy_api()
    config_hash = compute_config_hash(
        strategy_id, strategy_version, normalized_params)
    try:
        return api.StrategyConfig(
            strategy_id=strategy_id,
            strategy_version=strategy_version,
            params=normalized_params,
            config_hash=config_hash,
            origin=origin,
            metadata=dict(metadata or {}),
        )
    except api.StrategyConfigError as exc:
        raise BridgeError(
            f"StrategyConfig отклонён Stage A: {exc}") from exc


def stage_a_version_info() -> "dict[str, str]":
    """Зафиксированные константы формата hash Stage A (для отчётов)."""
    api = get_strategy_api()
    info = {}
    for name in ("CONFIG_HASH_VERSION", "CONFIG_HASH_ALGORITHM",
                 "CONFIG_HASH_LENGTH"):
        if hasattr(api, name):
            info[name] = str(getattr(api, name))
    return info


def assert_public_api_unchanged() -> None:
    """Проверка сигнатур ключевых функций Stage A (контракт моста).

    Расхождение сигнатур означает изменение ПРИНЯТОГО API — BridgeError
    (fail-closed: H.2 не может молча работать поверх изменённого API).
    """
    api = get_strategy_api()
    expected = {
        "validate_params_against_specs": ("specs", "params"),
        "normalize_params_by_specs": ("specs", "params"),
        "compute_config_hash": ("strategy_id", "strategy_version",
                                "params"),
    }
    for func_name, expected_args in expected.items():
        func = getattr(api, func_name, None)
        if func is None or not callable(func):
            raise BridgeError(
                f"strategy_api.{func_name} отсутствует или не callable")
        try:
            actual_args = tuple(
                inspect.signature(func).parameters.keys())
        except (TypeError, ValueError) as exc:
            raise BridgeError(
                f"strategy_api.{func_name}: сигнатура нечитаема: "
                f"{exc}") from exc
        # Позиционные параметры до любого keyword-only разрыва.
        positional = []
        for param_name, param in inspect.signature(func).parameters.items():
            if param.kind in (param.POSITIONAL_ONLY,
                              param.POSITIONAL_OR_KEYWORD):
                positional.append(param_name)
            else:
                break
        if tuple(positional[:len(expected_args)]) != tuple(expected_args):
            raise BridgeError(
                f"strategy_api.{func_name}: позиционные параметры "
                f"{tuple(positional)} не соответствуют контракту моста "
                f"{tuple(expected_args)}; публичный API Stage A изменился "
                "— перепривязка якоря H.2 требует явного решения "
                "владельца")

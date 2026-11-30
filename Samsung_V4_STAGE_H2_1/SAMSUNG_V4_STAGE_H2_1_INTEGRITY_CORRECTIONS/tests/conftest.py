# tests/conftest.py
# SAMSUNG V4 — STAGE H.2.1. Фикстуры тестов глубокой иммутабельности.
#
# Тесты H.2.1 запускаются ПРОТИВ ИНТЕГРИРОВАННОЙ папки H.2
# (см. INTEGRATION_INSTRUCTIONS.md): corrected_modules/* скопированы
# поверх Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY.
#
# FAIL-CLOSED ГЕЙТ ИНТЕГРАЦИИ: если исправления не установлены
# (validators/immutability.py отсутствует ИЛИ вложенная мутация Definition
# проходит без ошибки), сборка падает с явной инструкцией — тесты не могут
# «тихо» пройти против неисправленного кода.
#
# Окружение: корень H.2 добавляется в sys.path (первым); НИКАКИХ чтений
# окружения, сети и внешних путей. Мост Stage A находит принятый
# candidate/strategy_api.py детерминированным поиском предков (как в H.2).

import os
import sys

import pytest

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_H21_ROOT = os.path.dirname(_THIS_DIR)

H2_ROOT = None
_current = _H21_ROOT
for _ in range(8):
    _candidate = os.path.join(
        _current, "Samsung_V4_STAGE_H2",
        "SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY")
    if os.path.isfile(os.path.join(_candidate, "validators",
                                   "canonical.py")):
        H2_ROOT = _candidate
        break
    _parent = os.path.dirname(_current)
    if _parent == _current:
        break
    _current = _parent

if H2_ROOT is None:
    raise pytest.UsageError(
        "H.2.1: не найдена интегрированная папка H.2 "
        "(Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_"
        "REGISTRY с validators/canonical.py). Поместите папку H.2.1 рядом "
        "с Samsung_V4_STAGE_H2 в корне репозитория и выполните "
        "INTEGRATION_INSTRUCTIONS.md.")

# --- ГЕЙТ ИНТЕГРАЦИИ (fail-closed) ------------------------------------------

if not os.path.isfile(os.path.join(H2_ROOT, "validators",
                                   "immutability.py")):
    raise pytest.UsageError(
        "H.2.1: validators/immutability.py отсутствует в папке H.2 — "
        "исправления не интегрированы. Выполните копирование файлов из "
        "corrected_modules/ согласно INTEGRATION_INSTRUCTIONS.md, затем "
        "повторите запуск тестов.")

if H2_ROOT not in sys.path:
    sys.path.insert(0, H2_ROOT)

from block_registry import BlockRegistry, register_initial_catalog  # noqa: E402
from strategy_definitions import DefinitionDocument  # noqa: E402


def _integration_gate() -> None:
    """Функциональная проверка: вложенная мутация обязана быть
    отклонена. На неисправленном H.2 она проходила бы молча."""
    document = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    try:
        document.entry_logic["mandatory"][0]["condition_id"] = "gate_x"
    except Exception:
        return
    raise pytest.UsageError(
        "H.2.1: вложенная мутация Definition ПРОШЛА — интеграция не "
        "выполнена или выполнена частично. Тесты отключены (fail-closed).")


# --- Канонические fixture-данные (копия H.2 tests/conftest.py) --------------

CANONICAL_DEFINITION = {
    "schema_version": "strategy_definition_v1",
    "strategy_id": "user_trend_example",
    "strategy_version": "1.0.0",
    "family": "trend_following",
    "name": "User Trend Example",
    "description": "Архитектурный fixture Stage H.2 (тестовое определение)",
    "blocks": [
        {"instance_id": "trend_filter", "block_id": "adx_regime",
         "block_version": "1.0.0", "role": "entry_filter"},
        {"instance_id": "momentum", "block_id": "macd",
         "block_version": "1.0.0", "role": "entry_confirmation"},
        {"instance_id": "vol_filter", "block_id": "relative_volume",
         "block_version": "1.0.0", "role": "entry_filter"},
        {"instance_id": "exit_stop", "block_id": "initial_stop",
         "block_version": "1.0.0", "role": "exit_rule"},
        {"instance_id": "risk_budget", "block_id": "risk_per_trade",
         "block_version": "1.0.0", "role": "risk_declaration"},
    ],
    "parameters": [
        {"name": "entry_histogram_min", "param_type": "float",
         "minimum": 0.0, "required": True,
         "description": "Минимум гистограммы MACD (значение в профиле)"},
    ],
    "entry_logic": {
        "mandatory": [
            {"condition_id": "c_trend_mode", "instance_id": "trend_filter",
             "operator": "is_true"},
            {"condition_id": "c_momentum_up", "instance_id": "momentum",
             "operator": "gt", "operand_param": "entry_histogram_min"},
        ],
        "veto": [
            {"condition_id": "c_momentum_down", "instance_id": "momentum",
             "operator": "is_false"},
        ],
    },
    "exit_logic": {
        "rules": [{"rule_id": "r_initial_stop", "instance_id": "exit_stop",
                   "priority": 10}],
    },
    "constraints": {"long_only": True, "requires_calendar": False},
    "data_requirements": {"min_history_candles": 120},
}

CANONICAL_PARAMS = {
    "trend_filter.adx_period": 14,
    "trend_filter.trend_threshold": 25.0,
    "trend_filter.hysteresis_candles": 2,
    "momentum.fast_period": 12,
    "momentum.slow_period": 26,
    "momentum.signal_period": 9,
    "vol_filter.window": 20,
    "vol_filter.spike_factor": 1.5,
    "entry_histogram_min": 0.0,
    "exit_stop.stop_fraction": 0.02,
    "risk_budget.risk_fraction": 0.01,
}

# Definition со scoring-группой (для проверки вложенности уровней 3+).
SCORING_DEFINITION = dict(CANONICAL_DEFINITION)
SCORING_DEFINITION["entry_logic"] = {
    "mandatory": CANONICAL_DEFINITION["entry_logic"]["mandatory"],
    "scoring_groups": [{
        "group_id": "sg_momentum",
        "conditions": [
            {"condition_id": "c_momentum_strong", "instance_id": "momentum",
             "operator": "gt", "operand_param": "entry_histogram_min"},
        ],
        "weight_param": "entry_histogram_min",
    }],
}


def make_profile_mapping(profile_id: str = "conservative_demo",
                         profile_version: str = "1.0.0",
                         params: "dict | None" = None,
                         strategy_version: str = "1.0.0",
                         strategy_id: str = "user_trend_example",
                         created_at_utc: str = "2026-11-30T00:00:00Z"):
    params = dict(params) if params is not None else dict(CANONICAL_PARAMS)
    bindings = []
    for name in params:
        if "." in name:
            bindings.append({
                "param_name": name,
                "source": {"kind": "block_instance",
                           "instance_id": name.split(".", 1)[0]},
            })
        else:
            bindings.append({"param_name": name,
                             "source": {"kind": "definition"}})
    return {
        "schema_version": "parameter_profile_v1",
        "profile_id": profile_id,
        "profile_version": profile_version,
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
        "param_spec_bindings": bindings,
        "params": params,
        "created_at_utc": created_at_utc,
    }


def make_selection_mapping(selection_id: str = "SEL-000001",
                           scope=None,
                           profile_id: str = "conservative_demo") -> dict:
    return {
        "schema_version": "active_selection_v1",
        "selection_id": selection_id,
        "selection_mode": "MANUAL",
        "strategy_id": "user_trend_example",
        "strategy_version": "1.0.0",
        "profile_id": profile_id,
        "profile_version": "1.0.0",
        "scope": scope if scope is not None else
        {"scope_type": "INSTRUMENT", "figi": "BBG000000001",
         "ticker": "SBER"},
        "profile_hash": "a" * 64,
        "profile_content_sha256": "b" * 64,
        "config_hash": "c" * 64,
        "activated_at_utc": "2026-11-30T10:00:00Z",
        "activated_by": "manual",
    }


def make_block_registration(block_id: str = "test_block_a") -> dict:
    return {
        "block_id": block_id, "block_version": "1.0.0",
        "family": "volume", "purpose": "fixture записи реестра",
        "inputs": [], "outputs": ["x"],
        "param_specs": [
            {"name": "window", "param_type": "int", "minimum": 1,
             "required": True, "description": "окно"},
        ],
        "required_history_hint": 0, "stateful": False,
        "state_requirements": [],
        "historical_engine_compatibility": {"supported": False,
                                            "engines": [], "notes": ""},
        "usage_constraints": [], "contract_version": "block_contract_v1",
        "status": "REGISTERED", "fixture": False,
    }


# --- вспомогательный инструмент мутационных проверок -------------------------

def mutation_blocked(get_state, mutate) -> str:
    """Попытка мутации обязана НЕ изменить наблюдаемое состояние.

    Возвращает описание исхода:
      'exception:<Type>' — мутация отклонена исключением;
      'no-op'            — вызов прошёл без исключений, но состояние
                           не изменилось (мутации не произошло).
    AssertionError — состояние ИЗМЕНИЛОСЬ (нарушение иммутабельности).
    """
    import json
    snapshot = json.loads(json.dumps(
        get_state(), sort_keys=True, default=str))
    try:
        mutate()
    except Exception as exc:  # любое исключение = мутация отклонена
        return f"exception:{type(exc).__name__}"
    after = json.loads(json.dumps(
        get_state(), sort_keys=True, default=str))
    if snapshot != after:
        raise AssertionError(
            "ИММУТАБЕЛЬНОСТЬ НАРУШЕНА: мутация изменила состояние без "
            f"исключения (было {snapshot}, стало {after})")
    return "no-op"


def assert_plain_json(value, path: str = "$") -> None:
    """Результат as_dict() обязан состоять ТОЛЬКО из обычных
    JSON-совместимых структур (dict/list/скаляры)."""
    if value is None or isinstance(value, (str, bool, int, float)):
        return
    if isinstance(value, dict):
        for key, item in value.items():
            assert isinstance(key, str), f"{path}: ключ не строка"
            assert_plain_json(item, f"{path}.{key}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            assert_plain_json(item, f"{path}[{index}]")
        return
    raise AssertionError(
        f"{path}: внутренний специальный тип {type(value).__name__} "
        "попал в сериализованный документ (запрещено ТЗ H.2.1 §4.3)")


# --- fixtures ----------------------------------------------------------------

_integration_gate()


@pytest.fixture()
def registry():
    """Реестр с принятым начальным каталогом (31 блок, SPECIFIED)."""
    block_registry = BlockRegistry()
    register_initial_catalog(block_registry)
    return block_registry


@pytest.fixture()
def definition(registry):
    """Канонический fixture-definition (валидный против каталога)."""
    return DefinitionDocument.from_mapping(CANONICAL_DEFINITION)


@pytest.fixture()
def scoring_definition(registry):
    return DefinitionDocument.from_mapping(SCORING_DEFINITION)


@pytest.fixture()
def profile(registry, definition):
    from parameter_profiles import ParameterProfile
    from parameter_profiles.validate import validate_profile
    profile = ParameterProfile.from_mapping(make_profile_mapping())
    validate_profile(profile, definition, registry)
    return profile


@pytest.fixture()
def definition_store(definition):
    from strategy_definitions import DefinitionStore
    store = DefinitionStore()
    store.register(definition)
    return store


@pytest.fixture()
def profile_store(profile):
    from parameter_profiles import ProfileStore
    store = ProfileStore()
    store.register(profile)
    return store


@pytest.fixture()
def passport(definition, registry):
    from strategy_passports.builder import build_passport
    return build_passport(definition, registry)

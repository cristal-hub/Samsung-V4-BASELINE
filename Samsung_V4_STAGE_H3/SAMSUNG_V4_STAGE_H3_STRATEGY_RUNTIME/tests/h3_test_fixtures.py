# tests/h3_test_fixtures.py
# SAMSUNG V4 — STAGE H.3. Детерминированные fixture-данные тестов
# (общий модуль; импортируется и conftest.py, и тестовыми файлами).
#
# Имя модуля выбрано уникальным (h3_test_fixtures), чтобы исключить
# коллизии с тестовыми модулями принятых этапов в sys.path.

import json
import os

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_H3_ROOT = os.path.dirname(_THIS_DIR)

# Fixture-каталог технических блоков Runtime (3 блока, fixture=True).
RUNTIME_FIXTURE_CATALOG_PATH = os.path.join(
    _H3_ROOT, "runtime_test_blocks", "data",
    "runtime_test_fixture_catalog_v1.json")

with open(RUNTIME_FIXTURE_CATALOG_PATH, "r", encoding="utf-8") as _handle:
    RUNTIME_FIXTURE_CATALOG = json.load(_handle)

# Definition ТОЛЬКО из технических тестовых блоков (без торговой логики).
RUNTIME_TEST_DEFINITION = {
    "schema_version": "strategy_definition_v1",
    "strategy_id": "runtime_pipeline_demo",
    "strategy_version": "1.0.0",
    "family": "trend_following",
    "name": "Runtime Pipeline Demo",
    "description": ("Архитектурный fixture Stage H.3: технические "
                    "тестовые блоки Runtime, без торговой логики"),
    "blocks": [
        {"instance_id": "const_value", "block_id": "test_const_output",
         "block_version": "1.0.0", "role": "entry_confirmation"},
        {"instance_id": "counter", "block_id": "test_linear_counter",
         "block_version": "1.0.0", "role": "entry_filter"},
        {"instance_id": "price_delta", "block_id": "test_last_price_delta",
         "block_version": "1.0.0", "role": "entry_filter"},
    ],
}

# Параметры профиля (значения; нормализация — Stage A через H.2).
RUNTIME_TEST_PARAMS = {
    "const_value.value": 3.5,
    "counter.slope": 2.0,
    "counter.intercept": 1.0,
    "price_delta.scale": 1.0,
}

# Канонический definition H.2 (user_trend_example, реальные SPECIFIED
# блоки) — для проверки отказа исполнения SPECIFIED ONLY блоков.
CANONICAL_DEFINITION_H2 = {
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

H2_CANONICAL_PARAMS = {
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


def make_profile_mapping(profile_id: str = "runtime_demo_profile",
                         profile_version: str = "1.0.0",
                         params: "dict | None" = None,
                         strategy_id: str = "runtime_pipeline_demo",
                         strategy_version: str = "1.0.0",
                         created_at_utc: str = "2026-11-30T00:00:00Z"):
    """Mapping профиля с явными привязками ParamSpec 1:1 к params."""
    params = dict(params) if params is not None else dict(RUNTIME_TEST_PARAMS)
    bindings = []
    for name in sorted(params):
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

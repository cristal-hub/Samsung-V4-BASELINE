# tests/conftest.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Общая фикстурная база тестов Stage H.2.
#
# Окружение тестов: корень пакета H.2 добавляется в sys.path (первым);
# НИКАКИХ чтений окружения, сети и внешних путей. Мост Stage A находит
# принятый candidate/strategy_api.py детерминированным поиском предков.

import os
import sys

H2_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if H2_ROOT not in sys.path:
    sys.path.insert(0, H2_ROOT)

import pytest  # noqa: E402

from block_registry import BlockRegistry, register_initial_catalog  # noqa: E402
from strategy_definitions import DefinitionDocument  # noqa: E402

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
def definition_store(definition):
    from strategy_definitions import DefinitionStore
    store = DefinitionStore()
    store.register(definition)
    return store


@pytest.fixture()
def profile(registry, definition):
    from parameter_profiles import ParameterProfile
    from parameter_profiles.validate import validate_profile
    profile = ParameterProfile.from_mapping(make_profile_mapping())
    validate_profile(profile, definition, registry)
    return profile


@pytest.fixture()
def profile_store(profile):
    """Хранилище профилей с зарегистрированным каноническим профилем."""
    from parameter_profiles import ProfileStore
    store = ProfileStore()
    store.register(profile)
    return store

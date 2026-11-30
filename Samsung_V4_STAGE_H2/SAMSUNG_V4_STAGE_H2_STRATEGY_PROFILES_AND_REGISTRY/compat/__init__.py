# compat/__init__.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Мост к ПРИНЯТОМУ публичному API Stage A (strategy_api.py).
#
# Обоснование каталога compat/ (отклонение от рекомендуемой структуры
# ТЗ §3 задокументировано в README_STAGE_H2.md): единственная точка
# зависимости H.2 от принятых этапов. Все остальные слои H.2 работают
# ТОЛЬКО с bridge-конверсиями ParamSpec и делегированными функциями —
# вторая система валидации параметров отсутствует.

from .stage_a_bridge import (
    ACCEPTED_STRATEGY_API_SHA256,
    BridgeError,
    assert_public_api_unchanged,
    build_strategy_config,
    candidate_search_paths,
    compute_config_hash,
    get_strategy_api,
    locate_accepted_strategy_api,
    bridge_status,
    normalize_params,
    param_spec_from_dict,
    param_spec_to_dict,
    param_specs_from_dicts,
    reset_bridge_cache,
    sha256_of_file,
    stage_a_version_info,
    validate_params,
)

__all__ = [
    "ACCEPTED_STRATEGY_API_SHA256",
    "BridgeError",
    "assert_public_api_unchanged",
    "build_strategy_config",
    "candidate_search_paths",
    "compute_config_hash",
    "get_strategy_api",
    "locate_accepted_strategy_api",
    "bridge_status",
    "normalize_params",
    "param_spec_from_dict",
    "param_spec_to_dict",
    "param_specs_from_dicts",
    "reset_bridge_cache",
    "sha256_of_file",
    "stage_a_version_info",
    "validate_params",
]

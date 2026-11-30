# tests/test_i_stage_a_bridge.py
# SAMSUNG V4 — STAGE H.2. Дополнительная группа I: совместимость с
# публичным API Stage A (ТЗ §5, §16.9).
#   locate + SHA-якорь; ParamSpec-конверсии; делегирование валидации;
#   config_hash == StrategyConfig.config_hash Stage A; отказ при
#   изменённом принятым файле (fail-closed); отказ при отсутствии файла.

import os

import pytest

from compat import stage_a_bridge
from compat.stage_a_bridge import (
    ACCEPTED_STRATEGY_API_SHA256,
    BridgeError,
    assert_public_api_unchanged,
    build_strategy_config,
    candidate_search_paths,
    compute_config_hash,
    get_strategy_api,
    locate_accepted_strategy_api,
    normalize_params,
    param_spec_from_dict,
    param_spec_to_dict,
    param_specs_from_dicts,
    sha256_of_file,
    stage_a_version_info,
    validate_params,
)


def test_bridge_locates_accepted_strategy_api():
    path = locate_accepted_strategy_api()
    assert sha256_of_file(path) == ACCEPTED_STRATEGY_API_SHA256
    assert path.endswith("strategy_api.py")


def test_bridge_module_has_stage_a_public_api():
    api = get_strategy_api()
    for symbol in ("ParamSpec", "ParamType", "StrategyConfig",
                   "validate_params_against_specs",
                   "normalize_params_by_specs", "compute_config_hash"):
        assert hasattr(api, symbol)


def test_bridge_public_api_signatures_unchanged():
    assert_public_api_unchanged()


def test_param_spec_roundtrip():
    spec_dict = {
        "name": "period", "param_type": "int", "description": "Период",
        "required": True, "default": None, "minimum": 1,
        "maximum": None, "exclusive_maximum": False,
    }
    spec = param_spec_from_dict(spec_dict)
    restored = param_spec_to_dict(spec)
    assert restored == spec_dict


def test_param_spec_unknown_field_rejected():
    with pytest.raises(BridgeError, match="неизвестные поля"):
        param_spec_from_dict({"name": "x", "param_type": "int",
                              "surprise": True})


def test_param_spec_unknown_type_rejected():
    with pytest.raises(BridgeError, match="param_type"):
        param_spec_from_dict({"name": "x", "param_type": "complex"})


def test_duplicate_names_in_spec_set_rejected():
    specs = [{"name": "period", "param_type": "int"},
             {"name": "period", "param_type": "int"}]
    with pytest.raises(BridgeError, match="дубликат"):
        param_specs_from_dicts(specs)


def test_validation_delegated_to_stage_a():
    spec = param_spec_from_dict({"name": "level", "param_type": "float",
                                 "minimum": 0.0, "maximum": 1.0})
    assert validate_params([spec], {"level": 0.5}) == []
    errors = validate_params([spec], {"level": 1.5})
    assert errors and "максимума" in errors[0]
    errors = validate_params([spec], {"level": "high"})
    assert errors


def test_config_hash_matches_stage_a_strategy_config():
    api = get_strategy_api()
    spec = param_spec_from_dict({"name": "period", "param_type": "int",
                                 "minimum": 1})
    normalized = normalize_params([spec], {"period": 7})
    expected = api.compute_config_hash("s", "1.0.0", normalized)
    assert compute_config_hash("s", "1.0.0", normalized) == expected
    config = build_strategy_config("s", "1.0.0", normalized)
    assert config.config_hash == expected
    assert config.strategy_id == "s"


def test_build_strategy_config_rejects_bad_values():
    spec = param_spec_from_dict({"name": "level", "param_type": "float",
                                 "minimum": 0.0, "maximum": 1.0})
    normalized = normalize_params([spec], {"level": 0.5})
    api = get_strategy_api()
    with pytest.raises(BridgeError, match="Stage A"):
        build_strategy_config("s", "1.0.0", {"level": float("nan")})


def test_sha_anchor_rejects_modified_file(tmp_path):
    """Fail-closed: изменённый strategy_api.py не может быть подменой."""
    candidate_dir = tmp_path / "candidate"
    candidate_dir.mkdir()
    (candidate_dir / "strategy_api.py").write_text(
        "# tampered\nVALUE = 1\n", encoding="utf-8")
    with pytest.raises(BridgeError, match="SHA-256"):
        locate_accepted_strategy_api(explicit_root=str(tmp_path))


def test_missing_candidate_fails_with_instructions(tmp_path):
    with pytest.raises(BridgeError, match="не найден"):
        locate_accepted_strategy_api(explicit_root=str(tmp_path))


def test_search_paths_deterministic():
    paths = candidate_search_paths()
    assert paths[0].endswith(os.path.join("candidate", "strategy_api.py"))
    assert paths == candidate_search_paths()


def test_stage_a_version_info_fixed():
    info = stage_a_version_info()
    assert info["CONFIG_HASH_ALGORITHM"] == "sha256"
    assert info["CONFIG_HASH_LENGTH"] == "64"


def test_bridge_status_reports():
    status = stage_a_bridge.bridge_status()
    assert status["status"] == "OK"
    assert status["sha256"] == ACCEPTED_STRATEGY_API_SHA256

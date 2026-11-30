# tests/test_h_determinism.py
# SAMSUNG V4 — STAGE H.2. Группа H: Determinism tests (ТЗ §12.H).
#   повторная сериализация; повторное построение Passport; повторный
#   расчёт Definition hash; повторный расчёт Profile hash.
#   + parity канонизации с принятым Stage E (historical_engine.models),
#     если он доступен в окружении.

import json

from validators.canonical import canonical_json, canonical_sha256

from conftest import CANONICAL_DEFINITION, make_profile_mapping


def test_canonical_json_key_order_independent():
    a = canonical_json({"a": 1, "b": [2, {"z": 3, "y": 4}]})
    b = canonical_json({"b": [2, {"y": 4, "z": 3}], "a": 1})
    assert a == b
    assert a == '{"a":1,"b":[2,{"y":4,"z":3}]}'


def test_canonical_json_ascii_and_compact():
    text = canonical_json({"ключ": "значение"})
    assert "\\u043a\\u043b\\u044e\\u0447" in text
    assert " " not in text.replace("\\u0020", "")


def test_canonical_json_rejects_nan_and_inf():
    import pytest
    from validators.errors import H2Error
    with pytest.raises(H2Error):
        canonical_json({"x": float("nan")})
    with pytest.raises(H2Error):
        canonical_json({"x": float("inf")})


def test_canonical_json_rejects_non_json_types():
    import pytest
    from validators.errors import H2Error
    with pytest.raises(H2Error):
        canonical_json({"x": {1, 2}})
    with pytest.raises(H2Error):
        canonical_json({"x": object()})


def test_definition_hash_repeatable(definition):
    first = definition.definition_sha256()
    for _ in range(3):
        assert definition.definition_sha256() == first
    restored = __import__("strategy_definitions").DefinitionDocument \
        .from_mapping(json.loads(json.dumps(CANONICAL_DEFINITION)))
    assert restored.definition_sha256() == first


def test_profile_hash_repeatable(profile):
    from parameter_profiles.validate import profile_hash_of
    expected = profile_hash_of(profile)
    for _ in range(3):
        assert profile_hash_of(profile) == expected
    restored = __import__("parameter_profiles").ParameterProfile \
        .from_mapping(json.loads(json.dumps(profile.as_dict())))
    assert profile_hash_of(restored) == expected


def test_passport_rebuild_identical(definition, registry):
    from strategy_passports import build_passport
    p1 = build_passport(definition, registry)
    for _ in range(2):
        p2 = build_passport(definition, registry)
        assert p1.as_dict() == p2.as_dict()
        assert p1.passport_sha256 == p2.passport_sha256


def test_registry_catalog_sha_repeatable(registry):
    value = registry.catalog_sha256()
    assert registry.catalog_sha256() == value


def test_json_roundtrip_stability(definition, registry):
    """as_dict -> json.dumps -> json.loads -> from_mapping: identity
    сохраняется и по definition_sha256, и по config_hash профиля."""
    payload = json.loads(json.dumps(definition.as_dict()))
    restored = __import__("strategy_definitions").DefinitionDocument \
        .from_mapping(payload)
    assert restored.definition_sha256() == definition.definition_sha256()
    from parameter_profiles import ParameterProfile
    from parameter_profiles.validate import validate_profile
    profile_a = ParameterProfile.from_mapping(make_profile_mapping())
    validated_a = validate_profile(profile_a, definition, registry)
    profile_b = ParameterProfile.from_mapping(
        json.loads(json.dumps(make_profile_mapping())))
    validated_b = validate_profile(profile_b, restored, registry)
    assert validated_a.config_hash == validated_b.config_hash


def test_stage_e_canonicalization_parity():
    """Паритет конвенции канонизации с ПРИНЯТЫМ Stage E.

    Тест выполняется, когда собранный candidate (historical_engine)
    доступен в окружении; в standalone-окружении H.2 пропускается с
    явной пометкой (не является подменой: конвенция совпадает по
    спецификации и проверена здесь, когда источник доступен).
    """
    import sys
    import os
    h2_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parent = os.path.dirname(h2_root)
    candidate = os.path.join(parent, "candidate")
    if not os.path.isfile(os.path.join(candidate, "historical_engine",
                                       "models.py")):
        import pytest
        pytest.skip("historical_engine (Stage E) недоступен в "
                    "standalone-окружении H.2: parity выполняется в "
                    "каноническом candidate-окружении")
    if candidate not in sys.path:
        sys.path.insert(1, candidate)
    from historical_engine.models import canonical_json as stage_e_json
    corpus = [
        {"b": 1, "a": 2},
        {"list": [3, {"z": "s", "y": None}], "x": True},
        {"nested": {"deep": {"deeper": [1.5, -0.25, 100]}}},
        {"unicode": "строка", "empty": "", "zero": 0},
        [],
        {},
    ]
    for payload in corpus:
        assert canonical_json(payload) == stage_e_json(payload), payload


def test_sha256_of_canonical_text_stable():
    text = canonical_json({"k": "v"})
    assert canonical_sha256({"k": "v"}) == \
        __import__("hashlib").sha256(text.encode("utf-8")).hexdigest()


def test_float_repr_conventions():
    """repr-семантика float (кратчайшее круговое представление):
    json.dumps использует repr для float — соглашение G.2/D."""
    assert canonical_json({"f": 0.1}) == '{"f":0.1}'
    assert canonical_json({"f": 1e21}) == '{"f":1e+21}'

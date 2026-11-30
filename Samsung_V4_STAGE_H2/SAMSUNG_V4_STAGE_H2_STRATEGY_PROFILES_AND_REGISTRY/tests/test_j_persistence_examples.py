# tests/test_j_persistence_examples.py
# SAMSUNG V4 — STAGE H.2. Дополнительная группа J: целостность
# документов (content_sha256) и согласованность поставляемых примеров.
#   * save/load definition и profile с штампом целостности;
#   * перезапись запрещена;
#   * примеры examples/ валидны против кода H.2 (failure = брак поставки).

import json
import os

import pytest

from validators.persistence import (
    CONTENT_SHA256_KEY,
    PersistenceError,
    load_json_file,
    stamp_document,
    verify_document_stamp,
    write_document_once,
)
from strategy_definitions.store import (
    DefinitionStore,
    load_definition_file,
    save_definition,
)
from parameter_profiles.store import (
    ProfileStore,
    load_profile_file,
    save_profile,
)
from parameter_profiles.validate import validate_profile
from conftest import CANONICAL_DEFINITION, make_profile_mapping

EXAMPLES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples")


def test_stamp_and_verify_roundtrip():
    document = {"a": 1, "nested": {"b": [1, 2, 3]}}
    stamped = stamp_document(document)
    assert CONTENT_SHA256_KEY in stamped
    assert verify_document_stamp(stamped) == stamped[CONTENT_SHA256_KEY]
    # документ-источник не изменён
    assert document == {"a": 1, "nested": {"b": [1, 2, 3]}}


def test_stamp_detects_tampering():
    stamped = stamp_document({"a": 1})
    tampered = dict(stamped)
    tampered["a"] = 2
    with pytest.raises(PersistenceError, match="НЕ СОВПАДАЕТ"):
        verify_document_stamp(tampered)
    missing = {"a": 1}
    with pytest.raises(PersistenceError, match="отсутствует"):
        verify_document_stamp(missing)


def test_write_once(tmp_path):
    target = write_document_once({"x": 1}, str(tmp_path), "doc.json")
    assert os.path.isfile(target)
    with pytest.raises(PersistenceError, match="перезапись"):
        write_document_once({"x": 1}, str(tmp_path), "doc.json")
    with pytest.raises(PersistenceError, match="не существует"):
        write_document_once({"x": 1}, str(tmp_path / "sub"), "doc.json")


def test_definition_save_load_roundtrip(registry, definition, tmp_path):
    out = os.path.join(str(tmp_path), "definitions")
    os.makedirs(out)
    path = save_definition(definition, out)
    loaded = load_definition_file(path)
    assert loaded.definition_sha256() == definition.definition_sha256()
    assert loaded.as_dict() == definition.as_dict()
    # повреждение файла -> отказ
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data["name"] = "Взломанное имя"
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    with pytest.raises(PersistenceError, match="НЕ СОВПАДАЕТ"):
        load_definition_file(path)


def test_profile_save_load_roundtrip(registry, definition, tmp_path):
    from parameter_profiles import ParameterProfile
    out = os.path.join(str(tmp_path), "profiles")
    os.makedirs(out)
    profile = ParameterProfile.from_mapping(make_profile_mapping())
    validate_profile(profile, definition, registry)
    path = save_profile(profile, out)
    loaded = load_profile_file(path)
    from parameter_profiles.validate import profile_hash_of
    assert profile_hash_of(loaded) == profile_hash_of(profile)
    assert loaded.params == profile.params


def test_shipped_examples_are_valid(registry):
    """Примеры поставки валидны против РЕАЛЬНОГО кода H.2."""
    definition_path = os.path.join(
        EXAMPLES_DIR, "user_trend_example.definition.json")
    assert os.path.isfile(definition_path)
    document = load_definition_file(definition_path)
    from strategy_definitions.validate import validate_references
    universe = validate_references(document, registry)
    assert universe
    # все профили примера валидны и попарно различны по config_hash
    config_hashes = set()
    for filename in sorted(os.listdir(EXAMPLES_DIR)):
        if not filename.endswith(".profile.json"):
            continue
        profile = load_profile_file(
            os.path.join(EXAMPLES_DIR, filename))
        validated = validate_profile(profile, document, registry)
        config_hashes.add(validated.config_hash)
    assert len(config_hashes) == 3  # три независимых профиля


def test_shipped_passport_matches_definition(registry):
    from strategy_passports import (
        StrategyPassport,
        build_passport,
        verify_passport,
    )
    definition_path = os.path.join(
        EXAMPLES_DIR, "user_trend_example.definition.json")
    document = load_definition_file(definition_path)
    passport_path = os.path.join(
        EXAMPLES_DIR, "user_trend_example.passport.json")
    passport_data = load_json_file(passport_path)
    passport = StrategyPassport.from_mapping(passport_data)
    verify_passport(passport, document, registry)
    assert passport.passport_sha256 == \
        build_passport(document, registry).passport_sha256


def test_shipped_selection_records_valid():
    from active_selection import SelectionRecord
    selection_path = os.path.join(
        EXAMPLES_DIR, "active_selection_examples.jsonl")
    assert os.path.isfile(selection_path)
    count = 0
    with open(selection_path, "r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            record = SelectionRecord.from_mapping(json.loads(line))
            assert record.selection_mode == "MANUAL"
            count += 1
    assert count == 2


def test_definition_store_duplicate_and_require(registry, definition):
    store = DefinitionStore()
    store.register(definition)
    with pytest.raises(Exception, match="уже зарегистрирован"):
        store.register(definition)
    same_id_new_version = __import__("strategy_definitions") \
        .DefinitionDocument.from_mapping(
            {**CANONICAL_DEFINITION, "strategy_version": "1.1.0"})
    store.register(same_id_new_version)
    assert store.versions_of("user_trend_example") == ("1.0.0", "1.1.0")
    with pytest.raises(Exception, match="неизвестная стратегия"):
        store.require("user_trend_example", "9.9.9")

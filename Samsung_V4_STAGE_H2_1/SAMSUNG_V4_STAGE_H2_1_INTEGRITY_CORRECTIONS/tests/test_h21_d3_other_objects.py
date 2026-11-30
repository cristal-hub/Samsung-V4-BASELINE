# tests/test_h21_d3_other_objects.py
# SAMSUNG V4 — STAGE H.2.1. Группа D3: аудит иммутабельности остальных
# объектов H.2 (ТЗ H.2.1 §6): ParameterProfile, BlockRegistration,
# SelectionRecord, EngineEndorsement, BlockRegistry.
#
# Проверяется независимость объектов друг от друга: изменение одного
# профиля не затрагивает другой; изменение одной SelectionRecord не
# затрагивает историю других записей; изменение одного BlockRegistration
# не затрагивает другие записи Registry.

import pytest

from active_selection.log import SelectionLog
from active_selection.model import SelectionRecord
from block_registry.model import BlockRegistration, EngineEndorsement
from block_registry.registry import BlockRegistry
from parameter_profiles import ParameterProfile

from conftest import (
    CANONICAL_PARAMS,
    assert_plain_json,
    make_block_registration,
    make_profile_mapping,
    make_selection_mapping,
)


# --- ParameterProfile ----------------------------------------------------------

def test_d3_1_profile_params_mutation_blocked(profile):
    with pytest.raises(Exception):
        profile.params["vol_filter.spike_factor"] = 9.9
    with pytest.raises(Exception):
        profile.params.update({"vol_filter.window": 999})
    assert profile.params["vol_filter.spike_factor"] == 1.5
    assert profile.params["vol_filter.window"] == 20


def test_d3_1b_profile_bindings_nested_mutation_blocked(profile):
    with pytest.raises(Exception):
        profile.param_spec_bindings[0]["param_name"] = "hacked"
    with pytest.raises(Exception):
        profile.param_spec_bindings[0]["source"]["kind"] = "definition"
    with pytest.raises(Exception):
        profile.param_spec_bindings[0]["source"].update({"kind": "x"})
    binding = profile.param_spec_bindings[0]
    assert binding["param_name"] == "trend_filter.adx_period"
    assert binding["source"]["kind"] == "block_instance"


def test_d3_2_profiles_independent(profile):
    mapping_a = make_profile_mapping(profile_id="alpha_demo")
    mapping_b = make_profile_mapping(
        profile_id="beta_demo",
        params={**CANONICAL_PARAMS, "vol_filter.spike_factor": 2.0})
    profile_a = ParameterProfile.from_mapping(mapping_a)
    profile_b = ParameterProfile.from_mapping(mapping_b)
    assert profile_a.params["vol_filter.spike_factor"] == 1.5
    assert profile_b.params["vol_filter.spike_factor"] == 2.0
    # изменение mapping-источника одного не влияет на другой
    mapping_a["params"]["vol_filter.spike_factor"] = 42
    assert profile_a.params["vol_filter.spike_factor"] == 1.5
    assert profile_b.params["vol_filter.spike_factor"] == 2.0


def test_d3_2b_profile_as_dict_and_identity_independent(profile):
    document = profile.as_dict()
    identity = profile.identity_payload()
    assert_plain_json(document)
    assert_plain_json(identity)
    document["params"]["vol_filter.spike_factor"] = 9.9
    document["param_spec_bindings"][0]["source"]["kind"] = "definition"
    identity["params"]["vol_filter.spike_factor"] = 0.0
    assert profile.params["vol_filter.spike_factor"] == 1.5
    assert profile.param_spec_bindings[0]["source"]["kind"] == \
        "block_instance"
    # повторные вызовы снова чисты и эквивалентны
    assert profile.as_dict()["params"]["vol_filter.spike_factor"] == 1.5


def test_d3_2c_two_loads_do_not_share_containers(profile):
    first = ParameterProfile.from_mapping(make_profile_mapping())
    second = ParameterProfile.from_mapping(make_profile_mapping())
    assert first.params is not second.params
    assert first.param_spec_bindings[0] is not second.param_spec_bindings[0]
    assert first.identity_payload() == second.identity_payload()


# --- BlockRegistration ------------------------------------------------------------

def test_d3_3_registration_param_specs_mutation_blocked():
    entry = BlockRegistration.from_mapping(make_block_registration())
    with pytest.raises(Exception):
        entry.param_specs[0]["name"] = "hacked"
    with pytest.raises(Exception):
        entry.param_specs[0]["minimum"] = -1
    with pytest.raises(Exception):
        entry.param_specs[0].update({"required": False})
    assert entry.param_specs[0]["name"] == "window"
    assert entry.param_specs[0]["minimum"] == 1


def test_d3_3b_registration_source_mapping_isolation():
    source = make_block_registration()
    entry = BlockRegistration.from_mapping(source)
    source["param_specs"][0]["name"] = "hacked"
    source["param_specs"].append({"name": "ghost"})
    source["inputs"].append("ghost_input")
    assert entry.param_specs[0]["name"] == "window"
    assert len(entry.param_specs) == 1
    assert entry.inputs == ()


def test_d3_4_registrations_independent():
    source_a = make_block_registration("test_iso_x")
    source_b = make_block_registration("test_iso_y")
    entry_a = BlockRegistration.from_mapping(source_a)
    entry_b = BlockRegistration.from_mapping(source_b)
    assert entry_a.param_specs[0] is not entry_b.param_specs[0]
    # два reестра из ОДНОГО mapping тоже не разделяют записи
    registry_one = BlockRegistry()
    registry_two = BlockRegistry()
    registry_one.register(make_block_registration("shared_block"))
    registry_two.register(make_block_registration("shared_block"))
    got_one = registry_one.require("shared_block", "1.0.0")
    got_two = registry_two.require("shared_block", "1.0.0")
    assert got_one is not got_two
    assert got_one.param_specs == got_two.param_specs


def test_d3_4b_promote_does_not_leak_between_entries():
    registry = BlockRegistry()
    registry.register(make_block_registration("prom_a"))
    registry.register(make_block_registration("prom_b"))
    promo_source = dict(make_block_registration("prom_a"),
                        status="IMPLEMENTED",
                        implementation_ref="tests.d3")
    promoted = registry.promote(promo_source)
    assert promoted.status.value == "IMPLEMENTED"
    assert registry.require("prom_a", "1.0.0").status.value == "IMPLEMENTED"
    assert registry.require("prom_b", "1.0.0").status.value == "REGISTERED"
    # изменение promote-маппинга задним числом не влияет на сохранённую
    # запись (регистрация хранит собственную замороженную копию)
    promo_source["param_specs"][0]["name"] = "hacked"
    promo_source["param_specs"].append({"name": "ghost"})
    stored = registry.require("prom_a", "1.0.0")
    assert stored.param_specs[0]["name"] == "window"
    assert len(stored.param_specs) == 1
    # записи разных блоков независимы
    assert stored is not registry.require("prom_b", "1.0.0")


def test_d3_4c_registration_as_dict_plain_json():
    entry = BlockRegistration.from_mapping(make_block_registration())
    document = entry.as_dict()
    assert_plain_json(document)
    document["param_specs"][0]["name"] = "hacked"
    assert entry.param_specs[0]["name"] == "window"


# --- EngineEndorsement (аудит: уже защищена, изменений не требуется) -----------------

def test_d3_5_endorsement_already_immutable():
    endorsement = EngineEndorsement.from_mapping({
        "engine_id": "historical_engine",
        "endorsement_ref": "evidence/h2_test_report",
        "endorsed_by": "stage_protocol",
        "endorsed_at_utc": "2026-11-30T00:00:00Z",
    })
    with pytest.raises(Exception):
        endorsement.engine_id = "hijacked"
    assert endorsement.as_dict()["engine_id"] == "historical_engine"


# --- SelectionRecord ------------------------------------------------------------------

def _record(scope, selection_id="SEL-000001"):
    return SelectionRecord.from_mapping(
        make_selection_mapping(selection_id=selection_id, scope=scope))


def test_d3_6_selection_scope_mutation_blocked():
    record = _record({"scope_type": "INSTRUMENT", "figi": "BBG000000001",
                      "ticker": "SBER"})
    with pytest.raises(Exception):
        record.scope["figi"] = "HACKED"
    with pytest.raises(Exception):
        record.scope.update({"scope_type": "GLOBAL"})
    assert record.scope["figi"] == "BBG000000001"
    assert record.scope["scope_type"] == "INSTRUMENT"


def test_d3_6b_selection_as_dict_independent():
    record = _record({"scope_type": "INSTRUMENT", "figi": "BBG000000001",
                      "ticker": "SBER"})
    document = record.as_dict()
    assert_plain_json(document)
    document["scope"]["figi"] = "HACKED"
    document["scope"]["scope_type"] = "GLOBAL"
    assert record.scope["figi"] == "BBG000000001"
    assert record.scope["scope_type"] == "INSTRUMENT"


def test_d3_7_selection_records_and_history_independent():
    log = SelectionLog()
    first = _record({"scope_type": "INSTRUMENT", "figi": "BBG000000001",
                     "ticker": "SBER"}, "SEL-000001")
    second = _record({"scope_type": "INSTRUMENT", "figi": "BBG000000002",
                      "ticker": "GAZP"}, "SEL-000002")
    log.append(first)
    log.append(second)
    history = log.history()
    assert isinstance(history, tuple)
    # записи не разделяют scope
    assert first.scope is not second.scope
    # изменение копии одной записи не влияет на журнал и вторую запись
    document = history[0].as_dict()
    document["scope"]["figi"] = "HACKED"
    document["profile_id"] = "ghost"
    assert history[0].scope["figi"] == "BBG000000001"
    assert history[1].scope["figi"] == "BBG000000002"
    assert log.current_for_instrument(
        "BBG000000001", "SBER").scope["figi"] == "BBG000000001"
    assert log.current_for_instrument(
        "BBG000000002", "GAZP").scope["figi"] == "BBG000000002"


def test_d3_7b_selection_source_mapping_isolation():
    mapping = make_selection_mapping()
    record = SelectionRecord.from_mapping(mapping)
    mapping["scope"]["figi"] = "HACKED"
    mapping["scope"]["ticker"] = "HACKED"
    assert record.scope["figi"] == "BBG000000001"
    assert record.scope["ticker"] == "SBER"


# --- реестр как контейнер -----------------------------------------------------------

def test_d3_8_registry_entries_tuple_and_deterministic():
    registry = BlockRegistry()
    registry.register(make_block_registration("zzz_block"))
    registry.register(make_block_registration("aaa_block"))
    entries = registry.entries()
    assert isinstance(entries, tuple)
    assert [e.block_id for e in entries] == ["aaa_block", "zzz_block"]
    assert registry.block_ids() == ("aaa_block", "zzz_block")
    assert registry.count() == 2

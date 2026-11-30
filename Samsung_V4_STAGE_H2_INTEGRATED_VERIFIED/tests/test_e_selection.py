# tests/test_e_selection.py
# SAMSUNG V4 — STAGE H.2. Группа E: Active Selection tests (ТЗ §12.E).
#   корректное назначение; неизвестная стратегия; неизвестный профиль;
#   несовместимая версия; отсутствие назначения; независимые назначения
#   разных инструментов; корректная история переключения.

import pytest

from active_selection import (
    ActiveSelectionManager,
    SelectionLog,
    SelectionLogStore,
    SelectionRecord,
    now_utc_iso,
)
from validators.errors import (
    NoActiveSelectionError,
    SelectionError,
)
from conftest import make_profile_mapping


def build_manager(definition_store, profile_store, registry):
    return ActiveSelectionManager(definition_store, profile_store, registry)


def test_correct_activation(profile, definition_store, profile_store,
                            registry):
    manager = build_manager(definition_store, profile_store, registry)
    record = manager.activate(
        strategy_id="user_trend_example", strategy_version="1.0.0",
        profile_id="conservative_demo", profile_version="1.0.0",
        scope="GLOBAL", activated_at_utc="2026-11-30T10:00:00Z")
    assert record.selection_mode == "MANUAL"
    assert record.strategy_id == "user_trend_example"
    assert record.profile_id == "conservative_demo"
    assert len(record.config_hash) == 64
    assert record.selection_id == "SEL-000001"
    assert record.activated_at_utc == "2026-11-30T10:00:00Z"


def test_unknown_strategy_rejected(profile_store, registry):
    from strategy_definitions import DefinitionStore
    manager = build_manager(DefinitionStore(), profile_store, registry)
    with pytest.raises(SelectionError, match="неизвестная стратегия"):
        manager.activate(strategy_id="ghost_strategy",
                         strategy_version="1.0.0",
                         profile_id="conservative_demo",
                         profile_version="1.0.0")


def test_unknown_profile_rejected(definition_store, registry):
    from parameter_profiles import ProfileStore
    manager = build_manager(definition_store, ProfileStore(), registry)
    with pytest.raises(SelectionError, match="неизвестный профиль"):
        manager.activate(strategy_id="user_trend_example",
                         strategy_version="1.0.0",
                         profile_id="ghost_profile",
                         profile_version="1.0.0")


def test_unknown_profile_version_rejected(definition_store, profile_store,
                                          registry):
    manager = build_manager(definition_store, profile_store, registry)
    with pytest.raises(SelectionError, match="неизвестный профиль"):
        manager.activate(strategy_id="user_trend_example",
                         strategy_version="1.0.0",
                         profile_id="conservative_demo",
                         profile_version="9.9.9")


def test_definition_version_mismatch_rejected(definition_store, profile_store,
                                              registry):
    manager = build_manager(definition_store, profile_store, registry)
    with pytest.raises(SelectionError, match="неизвестная стратегия"):
        manager.activate(strategy_id="user_trend_example",
                         strategy_version="2.0.0",
                         profile_id="conservative_demo",
                         profile_version="1.0.0")


def test_adaptive_mode_rejected(definition_store, profile_store, registry):
    """ТЗ §8: реализован только MANUAL; ADAPTIVE — последующие этапы."""
    manager = build_manager(definition_store, profile_store, registry)
    with pytest.raises(SelectionError, match="MANUAL"):
        SelectionRecord.from_mapping({
            "schema_version": "active_selection_v1",
            "selection_id": "SEL-000001",
            "selection_mode": "ADAPTIVE",
            "strategy_id": "user_trend_example",
            "strategy_version": "1.0.0",
            "profile_id": "conservative_demo",
            "profile_version": "1.0.0",
            "scope": {"scope_type": "GLOBAL"},
            "profile_hash": "0" * 64,
            "profile_content_sha256": "0" * 64,
            "config_hash": "0" * 64,
            "activated_at_utc": "2026-11-30T00:00:00Z",
            "activated_by": "adaptive_selector_v0",
        })


def test_no_selection_is_explicit_error_not_random(definition_store,
                                                   profile_store, registry):
    """ТЗ §8 правило 7: отсутствие назначения не выбирает случайный."""
    manager = build_manager(definition_store, profile_store, registry)
    with pytest.raises(NoActiveSelectionError):
        manager.current_for_instrument("BBG000000001", "SBER")
    with pytest.raises(NoActiveSelectionError):
        manager.current_global()


def test_independent_instrument_assignments(definition_store, profile_store,
                                            registry):
    manager = build_manager(definition_store, profile_store, registry)
    manager.activate(strategy_id="user_trend_example",
                     strategy_version="1.0.0",
                     profile_id="conservative_demo",
                     profile_version="1.0.0", scope="GLOBAL",
                     activated_at_utc="2026-11-30T10:00:00Z")
    manager.activate(strategy_id="user_trend_example",
                     strategy_version="1.0.0",
                     profile_id="conservative_demo",
                     profile_version="1.0.0",
                     scope={"scope_type": "INSTRUMENT",
                            "figi": "BBG000000001", "ticker": "SBER"},
                     activated_at_utc="2026-11-30T10:01:00Z")
    sber = manager.current_for_instrument("BBG000000001", "SBER")
    other = manager.current_for_instrument("BBG000000002", "GAZP")
    assert sber.scope["scope_type"] == "INSTRUMENT"
    assert sber.selection_id == "SEL-000002"
    assert other.scope["scope_type"] == "GLOBAL"
    assert other.selection_id == "SEL-000001"


def test_instrument_override_takes_precedence(definition_store,
                                              profile_store, registry):
    manager = build_manager(definition_store, profile_store, registry)
    manager.activate(strategy_id="user_trend_example",
                     strategy_version="1.0.0",
                     profile_id="conservative_demo",
                     profile_version="1.0.0", scope="GLOBAL",
                     activated_at_utc="2026-11-30T10:00:00Z")
    manager.activate(strategy_id="user_trend_example",
                     strategy_version="1.0.0",
                     profile_id="conservative_demo",
                     profile_version="1.0.0",
                     scope={"scope_type": "INSTRUMENT",
                            "figi": "BBG000000001", "ticker": "SBER"},
                     activated_at_utc="2026-11-30T10:01:00Z")
    # Глобальное назначение ПОСЛЕ инструментального не отменяет override.
    manager.activate(strategy_id="user_trend_example",
                     strategy_version="1.0.0",
                     profile_id="conservative_demo",
                     profile_version="1.0.0", scope="GLOBAL",
                     activated_at_utc="2026-11-30T10:02:00Z")
    sber = manager.current_for_instrument("BBG000000001", "SBER")
    assert sber.selection_id == "SEL-000002"


def test_switch_history_preserved_in_order(definition_store, profile_store,
                                           registry):
    manager = build_manager(definition_store, profile_store, registry)
    for index in range(3):
        manager.activate(strategy_id="user_trend_example",
                         strategy_version="1.0.0",
                         profile_id="conservative_demo",
                         profile_version="1.0.0", scope="GLOBAL",
                         activated_at_utc=f"2026-11-30T1{index}:00:00Z")
    history = manager.history()
    assert [record.selection_id for record in history] == \
        ["SEL-000001", "SEL-000002", "SEL-000003"]
    current = manager.current_global()
    assert current.selection_id == "SEL-000003"


def test_activation_recomputes_config_hash(profile, definition_store,
                                           profile_store, registry):
    """config_hash в записи пересчитан Stage A, а не принят на веру."""
    from parameter_profiles.validate import validate_profile
    definition = definition_store.require("user_trend_example", "1.0.0")
    validated = validate_profile(profile, definition, registry)
    manager = build_manager(definition_store, profile_store, registry)
    record = manager.activate(strategy_id="user_trend_example",
                              strategy_version="1.0.0",
                              profile_id="conservative_demo",
                              profile_version="1.0.0", scope="GLOBAL")
    assert record.config_hash == validated.config_hash
    assert record.profile_hash == validated.profile_hash


def test_record_immutability(definition_store, profile_store, registry):
    manager = build_manager(definition_store, profile_store, registry)
    record = manager.activate(strategy_id="user_trend_example",
                              strategy_version="1.0.0",
                              profile_id="conservative_demo",
                              profile_version="1.0.0", scope="GLOBAL")
    with pytest.raises(Exception):
        record.selection_id = "SEL-999999"
    payload = record.as_dict()
    payload["config_hash"] = "f" * 64  # изменение копии не влияет
    assert record.config_hash != "f" * 64


def test_scope_validation(definition_store, profile_store, registry):
    manager = build_manager(definition_store, profile_store, registry)
    with pytest.raises(SelectionError, match="scope"):
        manager.activate(strategy_id="user_trend_example",
                         strategy_version="1.0.0",
                         profile_id="conservative_demo",
                         profile_version="1.0.0",
                         scope={"scope_type": "INSTRUMENT",
                                "figi": "BBG000000001"})
    with pytest.raises(SelectionError, match="scope"):
        manager.activate(strategy_id="user_trend_example",
                         strategy_version="1.0.0",
                         profile_id="conservative_demo",
                         profile_version="1.0.0",
                         scope={"scope_type": "GALAXY"})


def test_selection_log_store_write_once_and_reload(definition_store,
                                                   profile_store, registry,
                                                   tmp_path):
    import os
    manager = build_manager(definition_store, profile_store, registry)
    record = manager.activate(strategy_id="user_trend_example",
                              strategy_version="1.0.0",
                              profile_id="conservative_demo",
                              profile_version="1.0.0", scope="GLOBAL",
                              activated_at_utc="2026-11-30T10:00:00Z")
    selections_dir = str(tmp_path / "selections")
    os.makedirs(selections_dir)
    store = SelectionLogStore(selections_dir)
    saved_path = store.save(record)
    assert os.path.isfile(saved_path)
    # перезапись запрещена
    with pytest.raises(Exception, match="перезапись"):
        store.save(record)
    restored = store.load_all()
    assert len(restored.history()) == 1
    assert restored.history()[0].as_dict() == record.as_dict()
    # повторное append той же записи в пустой журнал корректно;
    # ДВУХ записей с одним selection_id журнал не допустит
    fresh = SelectionLog()
    fresh.append(record)
    with pytest.raises(SelectionError, match="нумерации"):
        fresh.append(record)


def test_log_store_requires_existing_directory(tmp_path):
    with pytest.raises(SelectionError, match="не существует"):
        SelectionLogStore(str(tmp_path / "missing"))


def test_activated_at_is_metadata_not_identity(definition_store,
                                               profile_store, registry):
    """Разное время активации одного профиля -> одинаковый config_hash
    (время не входит в identity; ТЗ §10)."""
    manager = build_manager(definition_store, profile_store, registry)
    first = manager.activate(strategy_id="user_trend_example",
                             strategy_version="1.0.0",
                             profile_id="conservative_demo",
                             profile_version="1.0.0", scope="GLOBAL",
                             activated_at_utc="2026-11-30T10:00:00Z")
    second = manager.activate(strategy_id="user_trend_example",
                              strategy_version="1.0.0",
                              profile_id="conservative_demo",
                              profile_version="1.0.0", scope="GLOBAL",
                              activated_at_utc="2099-01-01T00:00:00Z")
    assert first.config_hash == second.config_hash
    assert first.activated_at_utc != second.activated_at_utc


def test_now_utc_iso_format():
    stamp = now_utc_iso()
    assert stamp.endswith("Z") and "T" in stamp

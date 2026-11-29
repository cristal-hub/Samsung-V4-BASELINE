# tests/test_research_run_spec.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.2.
# Тесты ResearchRunSpec (ТЗ Stage G.2 §10.A).
#
# Локальные, офлайн, синтетические данные. Никакой сети, брокера,
# ордеров и исторических данных (автофикстура _no_network блокирует
# создание сокетов на время каждого теста — доказательство в
# NO_LIVE_NO_NETWORK_PROOF.txt).
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

from __future__ import annotations

import dataclasses
import json

import pytest

from research import (
    CALENDAR_MODE_ABSENT,
    CALENDAR_MODE_PRESENT,
    LEGACY_ENTRY_PROFILES,
    RESEARCH_RUN_SPEC_SCHEMA_VERSION,
    ResearchRunSpec,
    ResearchSpecError,
)


@pytest.fixture(autouse=True)
def _no_network():
    """Создание ЛЮБОГО сокета в тестах Stage G.2 запрещено."""
    import socket

    class _BlockedSocket(socket.socket):
        def __init__(self, *args, **kwargs):
            raise AssertionError(
                "сетевые операции запрещены в тестах Stage G.2 "
                "(NO NETWORK, ТЗ §3/§10)")

    original = socket.socket
    original_create = socket.create_connection
    socket.socket = _BlockedSocket

    def _blocked_create(*args, **kwargs):
        raise AssertionError(
            "socket.create_connection запрещён в тестах Stage G.2")

    socket.create_connection = _blocked_create
    try:
        yield
    finally:
        socket.socket = original
        socket.create_connection = original_create


def make_spec_mapping(**overrides):
    """Валидный набор полей spec (BASELINE + SANDBOX_TEST)."""
    mapping = {
        "schema_version": RESEARCH_RUN_SPEC_SCHEMA_VERSION,
        "engine_profile_id": "BASELINE",
        "legacy_entry_profile": "SANDBOX_TEST",
        "figi": "TESTFIGI1",
        "ticker": "TEST",
        "initial_cash": 100000.0,
        "lot_size": 10,
        "contract_multiplier": 1.0,
        "calendar_mode": CALENDAR_MODE_ABSENT,
        "calendar_sha256_expected": None,
        "data_source_id": "synthetic_deterministic_series",
        "data_sha256_expected": None,
    }
    mapping.update(overrides)
    return mapping


class TestCorrectAssembly:
    """§10.A: корректная сборка."""

    def test_constructor_builds_validated_spec(self):
        spec = ResearchRunSpec(**make_spec_mapping())
        spec.validate()  # повторная валидация допустима
        assert spec.engine_profile_id == "BASELINE"
        assert spec.legacy_entry_profile == "SANDBOX_TEST"
        assert spec.calendar_mode == CALENDAR_MODE_ABSENT

    def test_from_mapping_builds_validated_spec(self):
        spec = ResearchRunSpec.from_mapping(make_spec_mapping())
        assert spec.fingerprint() == ResearchRunSpec(
            **make_spec_mapping()).fingerprint()

    def test_spec_is_frozen(self):
        spec = ResearchRunSpec(**make_spec_mapping())
        with pytest.raises(dataclasses.FrozenInstanceError):
            spec.initial_cash = 200000.0  # type: ignore[misc]

    def test_profiles_tuple_matches_accepted_stage_a(self):
        # Принятый источник — strategies/legacy_samsung_v4/profiles.py;
        # копий нет, FORCE_TRADE среди профилей отсутствует (ТЗ §3).
        assert LEGACY_ENTRY_PROFILES == ("SANDBOX_TEST", "TECH_CHECK",
                                         "CONSERVATIVE")
        assert "FORCE_TRADE" not in LEGACY_ENTRY_PROFILES

    def test_fingerprint_deterministic(self):
        f1 = ResearchRunSpec(**make_spec_mapping()).fingerprint()
        f2 = ResearchRunSpec(**make_spec_mapping()).fingerprint()
        assert f1 == f2
        assert len(f1) == 64

    def test_fingerprint_changes_with_meaningful_field(self):
        base = ResearchRunSpec(**make_spec_mapping()).fingerprint()
        other = ResearchRunSpec(
            **make_spec_mapping(legacy_entry_profile="CONSERVATIVE")
        ).fingerprint()
        assert base != other


class TestUnknownOrMissing:
    """§10.A: неизвестные/отсутствующие элементы — fail-closed."""

    def test_unknown_key_rejected(self):
        with pytest.raises(ResearchSpecError, match="неизвестные ключи"):
            ResearchRunSpec.from_mapping(
                make_spec_mapping(unknown_field=1))

    def test_force_trade_key_rejected(self):
        # FORCE_TRADE не существует ни как профиль, ни как режим
        # (ТЗ §3): попытка протащить его в spec — отказ.
        with pytest.raises(ResearchSpecError, match="неизвестные ключи"):
            ResearchRunSpec.from_mapping(
                make_spec_mapping(force_trade=True))

    def test_missing_required_field_rejected(self):
        mapping = make_spec_mapping()
        del mapping["initial_cash"]
        with pytest.raises(ResearchSpecError,
                           match="отсутствуют обязательные поля"):
            ResearchRunSpec.from_mapping(mapping)

    def test_unknown_legacy_entry_profile_rejected(self):
        with pytest.raises(ResearchSpecError,
                           match="legacy_entry_profile"):
            ResearchRunSpec(
                **make_spec_mapping(legacy_entry_profile="FORCE_TRADE"))

    def test_unsupported_schema_version_rejected(self):
        with pytest.raises(ResearchSpecError, match="schema_version"):
            ResearchRunSpec(**make_spec_mapping(schema_version="v999"))

    def test_unknown_calendar_mode_rejected(self):
        with pytest.raises(ResearchSpecError, match="calendar_mode"):
            ResearchRunSpec(**make_spec_mapping(calendar_mode="SOMETIMES"))


class TestInvalidValues:
    """§10.A: недопустимые значения — fail-closed."""

    @pytest.mark.parametrize("bad_cash", [0, -5, "100000", True, None])
    def test_invalid_initial_cash(self, bad_cash):
        with pytest.raises(ResearchSpecError, match="initial_cash"):
            ResearchRunSpec(**make_spec_mapping(initial_cash=bad_cash))

    @pytest.mark.parametrize("bad_lot", [0, -1, 1.5, True, "10"])
    def test_invalid_lot_size(self, bad_lot):
        with pytest.raises(ResearchSpecError, match="lot_size"):
            ResearchRunSpec(**make_spec_mapping(lot_size=bad_lot))

    @pytest.mark.parametrize("bad_mult", [0, -1, "1.0", True])
    def test_invalid_contract_multiplier(self, bad_mult):
        with pytest.raises(ResearchSpecError, match="contract_multiplier"):
            ResearchRunSpec(
                **make_spec_mapping(contract_multiplier=bad_mult))

    @pytest.mark.parametrize("bad_name", ["", "   ", None, 42])
    def test_invalid_figi(self, bad_name):
        with pytest.raises(ResearchSpecError, match="figi"):
            ResearchRunSpec(**make_spec_mapping(figi=bad_name))

    def test_empty_ticker_rejected(self):
        with pytest.raises(ResearchSpecError, match="ticker"):
            ResearchRunSpec(**make_spec_mapping(ticker=""))

    def test_absent_calendar_with_expected_sha_is_contradiction(self):
        with pytest.raises(ResearchSpecError, match="противоречивая"):
            ResearchRunSpec(**make_spec_mapping(
                calendar_mode=CALENDAR_MODE_ABSENT,
                calendar_sha256_expected="a" * 64))

    def test_bad_sha256_format_rejected(self):
        with pytest.raises(ResearchSpecError,
                           match="calendar_sha256_expected"):
            ResearchRunSpec(**make_spec_mapping(
                calendar_mode=CALENDAR_MODE_PRESENT,
                calendar_sha256_expected="NOT-HEX"))

    def test_bad_data_sha256_format_rejected(self):
        with pytest.raises(ResearchSpecError,
                           match="data_sha256_expected"):
            ResearchRunSpec(**make_spec_mapping(
                data_sha256_expected="ZZ" * 32))

    def test_empty_data_source_id_rejected(self):
        with pytest.raises(ResearchSpecError, match="data_source_id"):
            ResearchRunSpec(**make_spec_mapping(data_source_id="  "))

    def test_control_characters_rejected(self):
        with pytest.raises(ResearchSpecError, match="figi"):
            ResearchRunSpec(**make_spec_mapping(figi="TEST\x01"))

    def test_nan_initial_cash_rejected(self):
        with pytest.raises(ResearchSpecError, match="initial_cash"):
            ResearchRunSpec(**make_spec_mapping(initial_cash=float("nan")))


class TestNoSilentDefaults:
    """Никаких умолчаний, неявно меняющих поведение (ТЗ §5)."""

    def test_spec_fields_have_no_defaults(self):
        # Каждое поле обязано быть задано явно: у dataclass нет
        # значений по умолчанию.
        defaults = {
            f.name: (f.default, f.default_factory)
            for f in dataclasses.fields(ResearchRunSpec)
        }
        for name, (default, factory) in defaults.items():
            assert default is dataclasses.MISSING, name
            assert factory is dataclasses.MISSING, name

    def test_spec_json_serializable_canonical(self):
        spec = ResearchRunSpec(**make_spec_mapping())
        payload = json.dumps(spec.canonical_dict(), sort_keys=True)
        assert json.loads(payload)["engine_profile_id"] == "BASELINE"

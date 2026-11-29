# tests/test_research_identity.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.2.
# Тесты identity sidecar (ТЗ Stage G.2 §10.D, §7).
#
# Правила идентичности (§7):
#   1. одинаковые настройки и одинаковые данные -> одинаковые хеши
#      конфигураций;
#   2. run_id может различаться между запусками;
#   3. timestamp НЕ входит в хеш конфигурации;
#   4. отсутствующий data_sha256 не подменяется фиктивным;
#   5. данные без проверяемой идентичности -> отказ;
#   6. sidecar однозначно связан с результатом прогона;
#   доп.: два результата сопоставимы только при совпадении
#   data_sha256 / strategy_config_hash / engine_config_sha256 /
#   календарной идентичности.
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone

import pytest

from research import (
    CALENDAR_MODE_ABSENT,
    CALENDAR_MODE_PRESENT,
    RESEARCH_RUN_SPEC_SCHEMA_VERSION,
    ResearchCompatibilityError,
    ResearchRunSpec,
    run_research,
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


def build_candles(count: int = 200):
    from historical_engine import Candle
    specs = []
    price = 100.0
    for i in range(count):
        close = 100.0 + 0.6 * i + 9.0 * math.sin(2 * math.pi * i / 18.0)
        open_ = price
        specs.append({"o": round(open_, 2),
                      "h": round(max(open_, close) + 0.4, 2),
                      "l": round(min(open_, close) - 0.4, 2),
                      "c": round(close, 2),
                      "v": 10000.0 + 300.0 * (i % 5)})
        price = close
    base = datetime(2024, 1, 2, 10, 0, tzinfo=timezone.utc)
    return [Candle(timestamp=base + timedelta(seconds=i * 60),
                   open=float(s["o"]), high=float(s["h"]),
                   low=float(s["l"]), close=float(s["c"]),
                   volume=float(s["v"]))
            for i, s in enumerate(specs)]


def make_engine_config(**overrides):
    from historical_engine import EngineConfig
    values = dict(
        figi="TESTFIGI1", ticker="TEST", initial_cash=100000.0,
        commission_rate=0.001, slippage_rate=0.0005,
        stop_loss_fraction=0.02, take_profit_fraction=None, lot_size=10,
        contract_multiplier=1.0, risk_per_trade_fraction=0.01,
        max_position_notional_fraction=0.5)
    values.update(overrides)
    return EngineConfig(**values)


def make_feed(candles=None, engine_config=None):
    from historical_engine import HistoricalDataFeed
    return HistoricalDataFeed.from_candles(
        candles if candles is not None else build_candles(),
        engine_config=engine_config
        if engine_config is not None else make_engine_config())


def make_spec(**overrides) -> ResearchRunSpec:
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
        "data_source_id": "synthetic_identity_checks",
        "data_sha256_expected": None,
    }
    mapping.update(overrides)
    return ResearchRunSpec(**mapping)


def run_into(spec, feed, tmp_path, registry=None):
    out_dir = tmp_path / "sidecars"
    out_dir.mkdir(exist_ok=True)
    return run_research(spec, feed, sidecar_dir=str(out_dir),
                        registry=registry)


class TestIdentityDeterminism:
    """§7 правило 1: одинаковые настройки и данные -> одинаковые хеши."""

    def test_same_inputs_same_identity_hashes(self, tmp_path):
        r1 = run_into(make_spec(), make_feed(), tmp_path)
        r2 = run_into(make_spec(), make_feed(), tmp_path)
        assert r1.identity["identity_core_sha256"] \
            == r2.identity["identity_core_sha256"]
        assert r1.identity["engine_config_sha256"] \
            == r2.identity["engine_config_sha256"]
        assert r1.identity["strategy_config_hash"] \
            == r2.identity["strategy_config_hash"]
        assert r1.identity["data_sha256"] == r2.identity["data_sha256"]
        assert r1.identity["spec_fingerprint"] \
            == r2.identity["spec_fingerprint"]
        # Хеш отчёта принятого движка тоже идентичен.
        assert r1.report["report_sha256"] == r2.report["report_sha256"]

    def test_run_id_may_differ_between_runs(self, tmp_path):
        """§7 правило 2: run_id экземпляра различается (метка времени),
        при этом хеши конфигураций равны."""
        import time
        r1 = run_into(make_spec(), make_feed(), tmp_path)
        time.sleep(0.01)  # гарантированно другой момент времени
        r2 = run_into(make_spec(), make_feed(), tmp_path)
        assert r1.run_id != r2.run_id
        assert r1.identity == r2.identity

    def test_no_timestamp_inside_identity_core(self, tmp_path):
        """§7 правило 3: timestamp не входит в хеш конфигурации."""
        result = run_into(make_spec(), make_feed(), tmp_path)
        identity = dict(result.identity)
        assert "created_at_utc" not in identity
        assert "run_id" not in identity
        payload = json.dumps(identity, sort_keys=True)
        sidecar_created = result.sidecar["created_at_utc"]
        assert sidecar_created not in payload

    def test_sidecar_file_is_canonical_json(self, tmp_path):
        from historical_engine.models import canonical_json
        result = run_into(make_spec(), make_feed(), tmp_path)
        with open(result.sidecar_path, "r", encoding="utf-8") as handle:
            text = handle.read()
        assert text == canonical_json(result.sidecar) + "\n"


class TestDataIdentity:
    """§7 правила 4-5 + сопоставимость по данным."""

    def test_data_change_changes_data_sha_and_report(self, tmp_path):
        candles_a = build_candles()
        candles_b = build_candles()
        # Детерминированная правка одной свечи -> другой набор данных.
        modified = candles_b[100]
        candles_b[100] = type(modified)(
            timestamp=modified.timestamp, open=modified.open,
            high=modified.high, low=modified.low,
            close=round(modified.close + 1.0, 2),
            volume=modified.volume)
        assert candles_a[100].close != candles_b[100].close
        r_a = run_into(make_spec(), make_feed(candles=candles_a), tmp_path)
        r_b = run_into(make_spec(), make_feed(candles=candles_b), tmp_path)
        assert r_a.identity["data_sha256"] != r_b.identity["data_sha256"]
        assert r_a.report["report_sha256"] \
            != r_b.report["report_sha256"]
        # Данные иного состава НЕ сопоставимы с прежним прогоном.
        assert r_a.identity["identity_core_sha256"] \
            != r_b.identity["identity_core_sha256"]

    def test_expected_data_sha_binding(self, tmp_path):
        feed = make_feed()
        expected = feed.data_sha256
        result = run_into(make_spec(data_sha256_expected=expected),
                          feed, tmp_path)
        assert result.identity["data_sha256"] == expected

    def test_missing_data_is_refused(self):
        """Отсутствие данных -> отказ (принятый Stage E фид не
        допускает пустую серию; фиктивная идентичность не создаётся)."""
        from historical_engine.models import DataFeedError
        with pytest.raises(DataFeedError):
            make_feed(candles=[])

    def test_data_sha256_is_always_present(self, tmp_path):
        """Прогон без проверяемой идентичности данных невозможен:
        data_sha256 фида обязателен и 64-hex (§7 правило 4-5)."""
        result = run_into(make_spec(), make_feed(), tmp_path)
        data_sha = result.identity["data_sha256"]
        assert isinstance(data_sha, str) and len(data_sha) == 64
        assert data_sha == result.report["metadata"]["data_sha256"]


class TestProfileIdentity:
    """Изменение профиля -> изменение соответствующих хешей."""

    @staticmethod
    def _registry_with_test_profile():
        """TEST-ONLY профиль (синтетические значения, помечены TEST,
        не являются рекомендацией; прецедент — тесты Stage G §9.2).
        Реестр теста содержит ПРИНЯТЫЙ BASELINE (то же объявление из
        DEFAULT_REGISTRY) + TEST-ONLY вариант комиссии."""
        from strategy_profiles.models import ProfileDefinition
        from strategy_profiles.registry import DEFAULT_REGISTRY, \
            ProfileRegistry
        from strategy_profiles.resolver import resolve_profile
        baseline = resolve_profile("BASELINE")
        params = dict(baseline.parameters)
        params["commission_rate"] = 0.002  # TEST-ONLY синтетика
        registry = ProfileRegistry()
        # Принятое объявление BASELINE — тот же immutable объект.
        registry.register(DEFAULT_REGISTRY.get("BASELINE"))
        registry.register(ProfileDefinition(
            profile_id="G2_IDENTITY_TEST",
            profile_version="1.0.0",
            parameters=params,
            description="TEST-ONLY: synthetic commission variant for "
                        "identity tests; NOT a recommendation"))
        return registry

    def test_profile_change_changes_engine_config_hash(self, tmp_path):
        registry = self._registry_with_test_profile()
        spec_a = make_spec()
        spec_b = make_spec(engine_profile_id="G2_IDENTITY_TEST")
        r_a = run_into(spec_a, make_feed(), tmp_path, registry=registry)
        r_b = run_into(spec_b, make_feed(), tmp_path, registry=registry)
        # Конфигурация движка изменилась (комиссия TEST-ONLY профиля).
        assert r_a.identity["engine_config_sha256"] \
            != r_b.identity["engine_config_sha256"]
        assert r_a.identity["engine_profile_hash"] \
            != r_b.identity["engine_profile_hash"]
        # Конфигурация входа НЕ изменилась (профиль Stage A тот же).
        assert r_a.identity["strategy_config_hash"] \
            == r_b.identity["strategy_config_hash"]
        # Данные те же.
        assert r_a.identity["data_sha256"] == r_b.identity["data_sha256"]

    def test_unknown_profile_via_registry_refused(self, tmp_path):
        # DEFAULT_REGISTRY содержит только BASELINE: неизвестный id
        # отклоняется принятым резолвером Stage G (fail-closed).
        with pytest.raises(Exception):
            run_into(make_spec(engine_profile_id="NOT_REGISTERED"),
                     make_feed(), tmp_path)


class TestCalendarIdentity:
    """§9: календарная идентичность; незаметная замена запрещена."""

    @staticmethod
    def _calendar_engine_config(sessions_spec):
        import dataclasses
        from historical_engine.calendar import TradingCalendar, \
            TradingSession
        sessions = tuple(
            TradingSession(
                open_time=datetime(2024, 1, 2, o, 0, tzinfo=timezone.utc),
                close_time=datetime(2024, 1, 2, c, 0, tzinfo=timezone.utc))
            for o, c in sessions_spec)
        calendar = TradingCalendar(sessions=sessions,
                                   label="identity_test")
        cfg = dataclasses.replace(make_engine_config(),
                                  calendar=calendar)
        return cfg, calendar

    def test_calendar_hash_in_identity_and_config(self, tmp_path):
        cfg, calendar = self._calendar_engine_config([(9, 20)])
        feed = make_feed(engine_config=cfg)
        result = run_into(
            make_spec(calendar_mode=CALENDAR_MODE_PRESENT), feed,
            tmp_path)
        cal_identity = result.identity["calendar"]
        assert cal_identity["mode"] == CALENDAR_MODE_PRESENT
        assert cal_identity["sha256"] == calendar.calendar_sha256()
        # engine_config_sha256 финальной конфигурации включает календарь
        # и отличается от fingerprint'а профиля (calendar=None).
        assert result.identity["engine_config_sha256"] \
            != result.identity["resolved_config_hash"]
        assert result.identity["engine_config_sha256"] \
            == feed.engine_config.config_sha256()

    def test_calendar_change_changes_calendar_hash(self, tmp_path):
        cfg_a, cal_a = self._calendar_engine_config([(9, 20)])
        cfg_b, cal_b = self._calendar_engine_config([(9, 12), (13, 20)])
        feed_a = make_feed(engine_config=cfg_a)
        feed_b = make_feed(engine_config=cfg_b)
        r_a = run_into(make_spec(calendar_mode=CALENDAR_MODE_PRESENT),
                       feed_a, tmp_path)
        r_b = run_into(make_spec(calendar_mode=CALENDAR_MODE_PRESENT),
                       feed_b, tmp_path)
        assert cal_a.calendar_sha256() != cal_b.calendar_sha256()
        assert r_a.identity["calendar"]["sha256"] \
            != r_b.identity["calendar"]["sha256"]
        assert r_a.identity["engine_config_sha256"] \
            != r_b.identity["engine_config_sha256"]

    def test_calendar_expected_sha_mismatch_refused(self, tmp_path):
        cfg, _calendar = self._calendar_engine_config([(9, 20)])
        feed = make_feed(engine_config=cfg)
        with pytest.raises(ResearchCompatibilityError):
            run_into(make_spec(calendar_mode=CALENDAR_MODE_PRESENT,
                               calendar_sha256_expected="2" * 64),
                     feed, tmp_path)

    def test_absent_mode_with_calendar_feed_refused(self, tmp_path):
        cfg, _calendar = self._calendar_engine_config([(9, 20)])
        feed = make_feed(engine_config=cfg)
        with pytest.raises(ResearchCompatibilityError):
            run_into(make_spec(calendar_mode=CALENDAR_MODE_ABSENT),
                     feed, tmp_path)


class TestSidecarResultBinding:
    """§7 правило 6: sidecar однозначно связан с результатом."""

    def test_binding_fields(self, tmp_path):
        result = run_into(make_spec(), make_feed(), tmp_path)
        engine_report = result.sidecar["engine_report"]
        assert engine_report["report_sha256"] \
            == result.report["report_sha256"]
        assert engine_report["engine_report_run_id"] \
            == result.report["metadata"]["run_id"]
        assert engine_report["segment_label"] \
            == result.report["metadata"]["segment_label"]
        # Связь с профилем и конфигурациями.
        assert result.sidecar["engine_config_sha256"] \
            == result.report["metadata"]["engine_config_sha256"]
        assert result.sidecar["strategy_config_hash"] \
            == result.report["metadata"]["strategy_config_hash"]
        assert result.sidecar["data_sha256"] \
            == result.report["metadata"]["data_sha256"]
        assert result.sidecar["run_id"] == result.run_id

    def test_sidecar_restorable_from_disk(self, tmp_path):
        result = run_into(make_spec(), make_feed(), tmp_path)
        with open(result.sidecar_path, "r", encoding="utf-8") as handle:
            restored = json.load(handle)
        assert restored == dict(result.sidecar)

    def test_stage_anchors_are_real_accepted_commits(self, tmp_path):
        result = run_into(make_spec(), make_feed(), tmp_path)
        anchors = result.sidecar["stage_anchors"]
        assert anchors["stage_g_accepted"] \
            == "bfe8f54ee19c69a94d5b126c9e166ee8e467a8fd"
        assert anchors["stage_f_accepted"] \
            == "7ab2b360388535914a9e3206890860d67dd17fb8"
        assert anchors["repo_head_after_stage_g1"] \
            == "674182f729aecfc9157900c69bf57ed9148d37b4"

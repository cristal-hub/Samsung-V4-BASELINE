# tests/test_research_run_adapter.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.2.
# Тесты Research Run Adapter (ТЗ Stage G.2 §10.B) и baseline parity
# (§10.C): прямой запуск принятого Stage E == запуск через адаптер.
#
# Локальные, офлайн, синтетические данные (детерминированные свечи).
# Никакой сети, брокера, ордеров, исторических данных.
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

from __future__ import annotations

import json
import math
import os
from datetime import datetime, timedelta, timezone

import pytest

from research import (
    CALENDAR_MODE_ABSENT,
    RESEARCH_RUN_SPEC_SCHEMA_VERSION,
    ResearchCompatibilityError,
    ResearchRunSpec,
    ResearchSpecError,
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


def _has_pandas_ta() -> bool:
    import importlib.util
    return importlib.util.find_spec("pandas_ta_classic") is not None


# --- детерминированные синтетические свечи ---------------------------------

def build_trend_osc_candles(count: int = 200):
    """Восходящий базовый тренд с осцилляцией: детерминированная серия,
    на которой принятая legacy-стратегия (SANDBOX_TEST) совершает
    реальные сделки (входы + выходы), что делает parity-сравнение
    содержательным: сделки, комиссии, проскальзывание, PnL, equity."""
    from historical_engine import Candle

    specs = []
    price = 100.0
    for i in range(count):
        close = 100.0 + 0.6 * i + 9.0 * math.sin(2 * math.pi * i / 18.0)
        open_ = price
        specs.append({
            "o": round(open_, 2),
            "h": round(max(open_, close) + 0.4, 2),
            "l": round(min(open_, close) - 0.4, 2),
            "c": round(close, 2),
            "v": 10000.0 + 300.0 * (i % 5),
        })
        price = close
    base = datetime(2024, 1, 2, 10, 0, tzinfo=timezone.utc)
    return [Candle(timestamp=base + timedelta(seconds=i * 60),
                   open=float(s["o"]), high=float(s["h"]),
                   low=float(s["l"]), close=float(s["c"]),
                   volume=float(s["v"]))
            for i, s in enumerate(specs)]


def make_engine_config():
    """Значения, идентичные канонической конфигурации Stage E
    (make_engine_config, tests/stage_e_tools.py) == профилю BASELINE."""
    from historical_engine import EngineConfig
    return EngineConfig(
        figi="TESTFIGI1", ticker="TEST", initial_cash=100000.0,
        commission_rate=0.001, slippage_rate=0.0005,
        stop_loss_fraction=0.02, take_profit_fraction=None, lot_size=10,
        contract_multiplier=1.0, risk_per_trade_fraction=0.01,
        max_position_notional_fraction=0.5)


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
        "data_source_id": "synthetic_trend_osc_deterministic",
        "data_sha256_expected": None,
    }
    mapping.update(overrides)
    return ResearchRunSpec(**mapping)


def make_feed(candles=None, engine_config=None):
    from historical_engine import HistoricalDataFeed
    return HistoricalDataFeed.from_candles(
        candles if candles is not None else build_trend_osc_candles(),
        engine_config=engine_config if engine_config is not None
        else make_engine_config())


# --- §10.B: adapter ---------------------------------------------------------

class TestAdapterHappyPath:
    def test_full_research_run(self, tmp_path):
        result = run_research(make_spec(), make_feed(),
                              sidecar_dir=str(tmp_path))
        assert result.report["report_schema"] \
            == "samsung_v4_stage_e_report_v1"
        assert result.report["metadata"]["strategy_id"] \
            == "legacy_samsung_v4"
        assert result.run_id.startswith("RR-")
        assert os.path.exists(result.sidecar_path)
        with open(result.sidecar_path, "r", encoding="utf-8") as handle:
            restored = json.load(handle)
        assert restored == dict(result.sidecar)
        assert result.adapter_version == "stage_g2_research_adapter_v1"

    def test_run_produces_real_trades_for_parity(self, tmp_path):
        if not _has_pandas_ta():
            pytest.skip("pandas_ta_classic недоступен: legacy-прогон "
                        "невозможен в этом окружении")
        result = run_research(make_spec(), make_feed(),
                              sidecar_dir=str(tmp_path))
        assert len(result.report["trades"]) >= 1

    def test_sidecar_contains_required_identity_fields(self, tmp_path):
        result = run_research(make_spec(), make_feed(),
                              sidecar_dir=str(tmp_path))
        sidecar = dict(result.sidecar)
        for field in (
            "schema_version", "run_id", "created_at_utc",
            "engine_profile_id", "engine_profile_hash",
            "engine_config_sha256", "legacy_entry_profile",
            "strategy_config_hash", "figi", "ticker", "initial_cash",
            "lot_size", "contract_multiplier", "data_sha256",
            "calendar", "adapter_version", "stage_anchors",
            "identity_core_sha256", "resolved_config_hash",
            "engine_report",
        ):
            assert field in sidecar, field
        assert sidecar["engine_report"]["report_sha256"] \
            == result.report["report_sha256"]

    def test_accepted_apis_were_used(self, tmp_path):
        """Прогон через адаптер использует принятые API: хеши
        результата совпадают с прямыми вызовами принятых модулей."""
        from strategy_profiles.resolver import resolve_profile
        from strategies.legacy_samsung_v4.strategy import \
            LegacySamsungV4Strategy

        result = run_research(make_spec(), make_feed(),
                              sidecar_dir=str(tmp_path))
        resolved = resolve_profile("BASELINE")
        assert result.identity["engine_profile_hash"] \
            == resolved.profile_hash
        assert result.identity["resolved_config_hash"] \
            == resolved.resolved_config_hash
        expected_strategy_cfg = LegacySamsungV4Strategy() \
            .build_regression_config("SANDBOX_TEST")
        assert result.identity["strategy_config_hash"] \
            == expected_strategy_cfg.config_hash
        # EngineConfig собран через ResolvedProfile.to_engine_config()
        # (calendar=None в ABSENT-режиме): config_sha256 совпадает.
        assert result.identity["engine_config_sha256"] \
            == resolved.to_engine_config().config_sha256()
        assert result.identity["engine_config_sha256"] \
            == result.identity["resolved_config_hash"]

    def test_adapter_does_not_mutate_inputs(self, tmp_path):
        from historical_engine.models import canonical_json, sha256_hex
        feed = make_feed()
        spec = make_spec()
        feed_hash_before = sha256_hex(
            canonical_json(feed.engine_config.canonical_dict()))
        data_before = feed.data_sha256
        spec_fp_before = spec.fingerprint()
        run_research(spec, feed, sidecar_dir=str(tmp_path))
        assert feed.data_sha256 == data_before
        assert spec.fingerprint() == spec_fp_before
        assert sha256_hex(
            canonical_json(feed.engine_config.canonical_dict())) \
            == feed_hash_before


class TestAdapterFailClosed:
    def test_unknown_engine_profile_no_fallback_no_sidecar(self, tmp_path):
        from strategy_profiles import UnknownProfileError
        feed = make_feed()
        with pytest.raises(UnknownProfileError):
            run_research(make_spec(engine_profile_id="NO_SUCH_PROFILE"),
                         feed, sidecar_dir=str(tmp_path))
        assert list(tmp_path.iterdir()) == []

    def test_unknown_legacy_profile_no_sidecar(self, tmp_path):
        # FORCE_TRADE в новой архитектуре отсутствует (ТЗ §3).
        # Первый барьер — белый список профилей в самой spec
        # (ResearchSpecError); собственное отклонение Stage A
        # (ValueError profiles.build_regression_params) — вторая
        # линия защиты, недостижимая через run_research для имён
        # вне белиого списка (defense in depth, задокументировано).
        feed = make_feed()
        with pytest.raises(ResearchSpecError, match="FORCE_TRADE"):
            run_research(make_spec(legacy_entry_profile="FORCE_TRADE"),
                         feed, sidecar_dir=str(tmp_path))
        assert list(tmp_path.iterdir()) == []

    def test_spec_profile_contradiction_rejected(self, tmp_path):
        feed = make_feed()
        with pytest.raises(ResearchCompatibilityError,
                           match="initial_cash"):
            run_research(make_spec(initial_cash=777777.0), feed,
                         sidecar_dir=str(tmp_path))
        assert list(tmp_path.iterdir()) == []

    def test_wrong_figi_in_spec_rejected(self, tmp_path):
        feed = make_feed()
        with pytest.raises(ResearchCompatibilityError, match="figi"):
            run_research(make_spec(figi="OTHERFIGI"), feed,
                         sidecar_dir=str(tmp_path))

    def test_feed_instrument_mismatch_rejected(self, tmp_path):
        cfg = make_engine_config()
        feed = make_feed(engine_config=cfg)
        with pytest.raises(ResearchCompatibilityError, match="figi"):
            run_research(make_spec(figi="TESTFIGI9"), feed,
                         sidecar_dir=str(tmp_path))

    def test_data_sha256_mismatch_rejected(self, tmp_path):
        feed = make_feed()
        with pytest.raises(ResearchCompatibilityError, match="data_sha256"):
            run_research(make_spec(data_sha256_expected="0" * 64), feed,
                         sidecar_dir=str(tmp_path))

    def test_calendar_mode_contradictions_rejected(self, tmp_path):
        feed = make_feed()
        # PRESENT при фиде без календаря — отказ.
        with pytest.raises(ResearchCompatibilityError, match="PRESENT"):
            run_research(make_spec(calendar_mode="PRESENT"), feed,
                         sidecar_dir=str(tmp_path))
        assert list(tmp_path.iterdir()) == []

    def test_calendar_sha_mismatch_rejected(self, tmp_path):
        feed, calendar = self._calendar_feed()
        with pytest.raises(ResearchCompatibilityError,
                           match="календаря"):
            run_research(
                make_spec(calendar_mode="PRESENT",
                          calendar_sha256_expected="1" * 64),
                feed, sidecar_dir=str(tmp_path))

    @staticmethod
    def _calendar_feed():
        import dataclasses
        from historical_engine.calendar import TradingCalendar, \
            TradingSession
        sessions = (TradingSession(
            open_time=datetime(2024, 1, 2, 9, 0, tzinfo=timezone.utc),
            close_time=datetime(2024, 1, 2, 20, 0, tzinfo=timezone.utc)),)
        calendar = TradingCalendar(sessions=sessions, label="test")
        # dataclasses.replace строит конфигурацию через ПРИНЯТЫЙ
        # конструктор EngineConfig (все проверки Stage E наследуются).
        cfg_with_cal = dataclasses.replace(make_engine_config(),
                                           calendar=calendar)
        return make_feed(engine_config=cfg_with_cal), calendar

    def test_wrong_feed_type_rejected(self, tmp_path):
        # Точный тип HistoricalDataFeed требуется (конвенция Stage E);
        # произвольные объекты отклоняются до обращения к фиду.
        with pytest.raises(ResearchCompatibilityError,
                           match="HistoricalDataFeed"):
            run_research(make_spec(), object(),
                         sidecar_dir=str(tmp_path))

    def test_incompatible_feed_config_rejected(self, tmp_path):
        """gap_policy фида != политики профиля — принятая проверка
        Stage E.1 (Correction 3) отклоняет; адаптер не подменяет."""
        from historical_engine.models import EngineConfig, EngineConfigError
        cfg = EngineConfig(
            figi="TESTFIGI1", ticker="TEST", initial_cash=100000.0,
            commission_rate=0.001, slippage_rate=0.0005,
            stop_loss_fraction=0.02, take_profit_fraction=None,
            lot_size=10, contract_multiplier=1.0,
            risk_per_trade_fraction=0.01,
            max_position_notional_fraction=0.5, gap_policy="STRICT")
        feed = make_feed(engine_config=cfg)
        with pytest.raises(EngineConfigError):
            run_research(make_spec(), feed, sidecar_dir=str(tmp_path))

    def test_fail_closed_leaves_no_sidecar_and_registry_intact(
            self, tmp_path):
        from strategy_profiles.resolver import resolve_profile
        feed = make_feed()
        with pytest.raises(ResearchCompatibilityError):
            run_research(make_spec(initial_cash=1.0), feed,
                         sidecar_dir=str(tmp_path))
        assert list(tmp_path.iterdir()) == []
        # Отказ не повредил принятый реестр: BASELINE разрешается.
        resolved = resolve_profile("BASELINE")
        assert resolved.profile_id == "BASELINE"
        # Повторный валидный прогон после отказа работает.
        result = run_research(make_spec(), feed,
                              sidecar_dir=str(tmp_path))
        assert result.report["metadata"]["strategy_id"] \
            == "legacy_samsung_v4"


# --- §10.C: baseline parity --------------------------------------------------

class TestBaselineParity:
    """Прямой запуск принятого Stage E == запуск через адаптер
    при полностью одинаковых настройках (ТЗ §10.C)."""

    @staticmethod
    def _direct_stage_e_report(candles):
        """Прямой путь через ТОЛЬКО принятые API Stage A/G/E."""
        from historical_engine import BacktestEngine
        from strategy_profiles.resolver import resolve_profile
        from strategies.legacy_samsung_v4.strategy import \
            LegacySamsungV4Strategy

        resolved = resolve_profile("BASELINE")
        engine_config = resolved.to_engine_config()
        feed = make_feed(candles=candles, engine_config=engine_config)
        strategy = LegacySamsungV4Strategy()
        strategy_config = strategy.build_regression_config("SANDBOX_TEST")
        engine = BacktestEngine(strategy=strategy,
                                strategy_config=strategy_config,
                                engine_config=engine_config,
                                feed=feed)
        return engine.run_full()

    def test_adapter_equals_direct_stage_e_run(self, tmp_path):
        if not _has_pandas_ta():
            pytest.skip("pandas_ta_classic недоступен: legacy-прогон "
                        "невознан в этом окружении")
        candles = build_trend_osc_candles()
        direct = self._direct_stage_e_report(candles)
        result = run_research(make_spec(), make_feed(candles=candles),
                              sidecar_dir=str(tmp_path))
        # Полная побитовая идентичность отчётов принятого движка.
        assert result.report["report_sha256"] == direct["report_sha256"]
        assert result.report["metadata"] == direct["metadata"]

        # Явные сравнения по категориям ТЗ §10.C (для наглядности
        # аудита; следствие report_sha256-идентичности):
        # * количество сделок и их параметры;
        assert len(result.report["trades"]) == len(direct["trades"])
        for adapter_trade, direct_trade in zip(result.report["trades"],
                                               direct["trades"]):
            assert adapter_trade["entry_exec_price"] \
                == direct_trade["entry_exec_price"]
            assert adapter_trade["exit_exec_price"] \
                == direct_trade["exit_exec_price"]
            assert adapter_trade["entry_commission"] \
                == direct_trade["entry_commission"]
            assert adapter_trade["exit_commission"] \
                == direct_trade["exit_commission"]
            assert adapter_trade["entry_slippage_cost"] \
                == direct_trade["entry_slippage_cost"]
            assert adapter_trade["exit_slippage_cost"] \
                == direct_trade["exit_slippage_cost"]
            assert adapter_trade["pnl_net"] == direct_trade["pnl_net"]
            assert adapter_trade["exit_type"] \
                == direct_trade["exit_type"]
            assert adapter_trade["entry_timestamp_iso"] \
                == direct_trade["entry_timestamp_iso"]
            assert adapter_trade["exit_timestamp_iso"] \
                == direct_trade["exit_timestamp_iso"]
        # * equity curve и итоговые метрики;
        assert result.report["equity_curve"] == direct["equity_curve"]
        assert result.report["statistics"] == direct["statistics"]
        # * комиссии и проскальзывание;
        assert result.report["costs"] == direct["costs"]
        # * итоговый PnL.
        final_adapter = result.report["equity_curve"][-1]["equity"]
        final_direct = direct["equity_curve"][-1]["equity"]
        assert final_adapter == final_direct

    def test_signal_sequence_identical(self, tmp_path):
        """Последовательность решений (сигналов) идентична: журнал
        событий прогона побитово совпадает (report_sha256)."""
        candles = build_trend_osc_candles()
        direct = self._direct_stage_e_report(candles)
        result = run_research(make_spec(), make_feed(candles=candles),
                              sidecar_dir=str(tmp_path))
        assert result.report["report_sha256"] == direct["report_sha256"]
        # Отдельно: последовательность входов совпадает.
        direct_entries = [t["entry_candle_index"] for t in
                          direct["trades"]]
        adapter_entries = [t["entry_candle_index"] for t in
                           result.report["trades"]]
        assert direct_entries == adapter_entries

    def test_repeated_adapter_runs_are_deterministic(self, tmp_path):
        if not _has_pandas_ta():
            pytest.skip("pandas_ta_classic недоступен")
        candles = build_trend_osc_candles()
        dir_a = tmp_path / "run_a"
        dir_b = tmp_path / "run_b"
        dir_a.mkdir()
        dir_b.mkdir()
        r1 = run_research(make_spec(), make_feed(candles=candles),
                          sidecar_dir=str(dir_a))
        r2 = run_research(make_spec(), make_feed(candles=candles),
                          sidecar_dir=str(dir_b))
        assert r1.report["report_sha256"] == r2.report["report_sha256"]

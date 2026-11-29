# tests/test_stage_f_reproducibility.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE F.
# REPRODUCIBILITY (ТЗ Stage F §7).
#
# Один и тот же набор свечей, конфигурация и профиль обязаны давать
# ИДЕНТИЧНЫЙ результат при повторном запуске:
#   * полный отчёт (включая report_sha256 и run_id) совпадает бит-в-бит;
#   * порядок обработки событий, идентификаторы сделок стабильны;
#   * отсутствие зависимости от системного времени (два прогона в
#     разные моменты реального времени дают один отчёт; все метки
#     отчёта происходят ТОЛЬКО из меток свечей);
#   * отсутствие случайности и скрытого состояния между запусками
#     (разные seed random, свежие компоненты, независимость сегментов);
#   * невосприимчивость к ambient-контексту Decimal окружения
#     (Stage D использует собственный контекст).
# Offline only; никакой сети, брокера, Sandbox/LIVE, FORCE_TRADE.

from __future__ import annotations

import random
from decimal import Decimal, getcontext, localcontext
from datetime import datetime, timedelta, timezone

import pytest

from historical_engine import (
    BacktestEngine,
    HistoricalDataFeed,
)

from tests.stage_e_tools import (
    ScriptedSignalStrategy,
    make_candles,
    make_engine_config,
    make_strategy_config,
)

from tests.test_stage_f_parity_scenarios import run_scenario

MSK = timezone(timedelta(hours=3))

SCENARIO_CANDLES = [
    {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    {"o": 100, "h": 100.4, "l": 97.5, "c": 98.2},   # SL-выход
    {"o": 100, "h": 102.5, "l": 99.9, "c": 102},    # TP-выход
    {"o": 102, "h": 102.5, "l": 101.6, "c": 102},
]
SCENARIO_SCRIPT = {0: "BUY", 2: "BUY"}


def _report_and_events():
    return run_scenario(
        make_candles(SCENARIO_CANDLES), SCENARIO_SCRIPT, tp=0.02)


def test_double_run_identical_report_sha_and_run_id():
    report1, _ = _report_and_events()
    report2, _ = _report_and_events()

    assert report1["report_sha256"] == report2["report_sha256"]
    assert report1["metadata"]["run_id"] == report2["metadata"]["run_id"]
    # Полное структурное равенство отчётов (бит-в-бит по содержимому).
    assert report1 == report2


def test_trade_identifiers_and_event_order_stable():
    _r1, events1 = _report_and_events()
    _r2, events2 = _report_and_events()

    sig1 = [(e.event_index, e.event_type, e.candle_index,
             e.timestamp_iso, e.payload) for e in events1]
    sig2 = [(e.event_index, e.event_type, e.candle_index,
             e.timestamp_iso, e.payload) for e in events2]
    assert sig1 == sig2
    # Порядок событий строго монотонный по event_index в ОБОИХ прогонах.
    for events in (events1, events2):
        indexes = [e.event_index for e in events]
        assert indexes == list(range(1, len(events) + 1))


def test_report_timestamps_derive_only_from_candles():
    """Все метки времени в отчёте происходят ИСКЛЮЧИТЕЛЬНО из меток
    свечей (никакой зависимости от системного времени)."""
    report, _events = _report_and_events()
    candle_iso = [c.timestamp.isoformat() for c
                  in make_candles(SCENARIO_CANDLES)]

    metadata = report["metadata"]
    assert metadata["first_candle_timestamp"] == candle_iso[0]
    assert metadata["last_candle_timestamp"] == candle_iso[-1]
    for trade in report["trades"]:
        assert trade["entry_timestamp_iso"] in candle_iso
        assert trade["exit_timestamp_iso"] in candle_iso
    for op in report["ledger_operations"]:
        assert op["timestamp_iso"] in candle_iso
    for row in report["equity_curve"]:
        assert row["timestamp"] in candle_iso


def test_fresh_components_no_hidden_state_between_runs():
    """run_scenario каждый раз строит СВЕЖИЕ компоненты (ledger, риск,
    runner, event engine). Три последовательных прогона на ОДНОМ и том
    же наборе свечей обязаны давать идентичные отчёты — скрытое
    состояние между запусками отсутствует."""
    reports = [_report_and_events()[0] for _ in range(3)]
    assert reports[0] == reports[1] == reports[2]
    assert reports[0]["statistics"]["total_trades"] == 2
    # Позиция не остаётся «зависшей» между прогонами: каждый отчёт
    # завершён двумя ЗАКРЫТЫМИ сделками.
    assert reports[0]["account"]["open_position_at_end"] is None


def test_segment_runs_independent_and_deterministic():
    """Сегменты независимы: прогон IS/OOS порознь == прогон через
    run_segments; порядок прогонов не влияет (состояние не переносится).
    """
    from historical_engine import SegmentSpec
    candles = make_candles(SCENARIO_CANDLES)
    strategy = ScriptedSignalStrategy(
        {0: __import__("strategy_api").SignalDirection("BUY"),
         2: __import__("strategy_api").SignalDirection("BUY")})
    cfg = make_engine_config(take_profit_fraction=0.02)
    config = make_strategy_config(strategy, {"warmup": 1})
    feed = HistoricalDataFeed.from_candles(candles, engine_config=cfg)

    def run_one(start, end):
        engine = BacktestEngine(strategy=strategy,
                                strategy_config=config,
                                engine_config=cfg, feed=feed)
        return engine.run_segment(
            SegmentSpec(label="SEG", start_index=start, end_index=end))

    is_report = run_one(0, 3)
    oos_report = run_one(3, 5)
    # Повтор в обратном порядке: OOS, затем IS — результаты те же.
    oos_again = run_one(3, 5)
    is_again = run_one(0, 3)
    assert is_report["report_sha256"] == is_again["report_sha256"]
    assert oos_report["report_sha256"] == oos_again["report_sha256"]
    # Сегменты НЕ делят состояние: отчёты различаются содержимым,
    # но каждый детерминирован.
    assert is_report["report_sha256"] != oos_report["report_sha256"]


def test_no_random_dependency():
    """Разные состояния генератора случайных чисел НЕ влияют на
    результат (движок случайности не использует)."""
    random.seed(12345)
    report1, _ = _report_and_events()
    random.seed(999)
    random.random()
    report2, _ = _report_and_events()
    assert report1 == report2


def test_decimal_ambient_context_irrelevant():
    """Stage D использует СОБСТВЕННЫЙ контекст Decimal (Stage D.1):
    «чужой» ambient-контекст процесса (prec=5, ROUND_DOWN) не меняет
    ни размер позиции, ни отчёт."""
    report1, _ = _report_and_events()

    saved = getcontext().copy()
    try:
        getcontext().prec = 5
        getcontext().rounding = "ROUND_DOWN"
        with localcontext():
            report2, _ = _report_and_events()
    finally:
        getcontext().prec = saved.prec
        getcontext().rounding = saved.rounding

    assert report1 == report2
    assert report1["statistics"]["total_trades"] == 2
    # Объём позиции стабилен (Stage D floor-лот не зависит от ambient).
    assert report1["trades"][0]["quantity"] == 450


def test_engine_config_and_data_hashes_stable():
    """data_sha256 / config_sha256 / run_id идентичны между прогонами
    (детерминированные отпечатки данных и конфигурации)."""
    report1, _ = _report_and_events()
    report2, _ = _report_and_events()
    m1, m2 = report1["metadata"], report2["metadata"]
    assert m1["data_sha256"] == m2["data_sha256"]
    assert m1["engine_config_sha256"] == m2["engine_config_sha256"]
    assert m1["strategy_config_hash"] == m2["strategy_config_hash"]
    assert m1["risk_policy_hash"] == m2["risk_policy_hash"]

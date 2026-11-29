# tests/test_stage_f_reporting_audit.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE F.
# REPORTING AUDIT (ТЗ Stage F §9).
#
# Проверка КОРРЕКТНОСТИ метрик, которые исторический движок уже
# рассчитывает, на детерминированном сценарии с двумя сделками
# (SL-убыток + TP-прибыль) с независимым пересчётом каждого значения:
#   * Total trades / Winning / Losing / Win rate;
#   * Gross profit / Gross loss / Net PnL / Profit Factor;
#   * Maximum Drawdown (сверка с кривой капитала);
#   * Average win / Average loss / Expectancy (average_trade_pnl_net);
#   * Commission / Adverse slippage cost / Favorable price improvement /
#     Total execution cost;
#   * Buy & Hold return.
# Метрики, которых НЕТ в отчёте (exposure, average holding time),
# фиксируются КАК ОГРАНИЧЕНИЕ: отсутствие ключа проверяется тестом,
# значения НЕ подменяются приблизительными (ТЗ §9).
# Offline only; никакой сети, брокера, Sandbox/LIVE, FORCE_TRADE.

from __future__ import annotations

import math

import pytest

from tests.stage_e_tools import make_candles

from tests.test_stage_f_parity_scenarios import (
    EXP_ENTRY_COMMISSION,
    EXP_ENTRY_ADVERSE,
    EXP_SL_COMMISSION,
    EXP_SL_ADVERSE,
    EXP_SL_PNL_NET,
    EXP_TP_COMMISSION,
    EXP_TP_ADVERSE,
    EXP_TP_PNL_NET,
    APPROX,
    run_scenario,
)

SCENARIO_CANDLES = [
    {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    {"o": 100, "h": 100.4, "l": 97.5, "c": 98.2},   # SL-выход
    {"o": 100, "h": 102.5, "l": 99.9, "c": 102},    # TP-выход
    {"o": 102, "h": 102.5, "l": 101.6, "c": 102},
]
SCENARIO_SCRIPT = {0: "BUY", 2: "BUY"}


def _sequential_trades_report():
    report, _events = run_scenario(
        make_candles(SCENARIO_CANDLES), SCENARIO_SCRIPT, tp=0.02)
    return report


def test_trade_counts_and_win_rate():
    report = _sequential_trades_report()
    stats = report["statistics"]
    assert stats["total_trades"] == 2
    assert stats["winning_trades"] == 1
    assert stats["losing_trades"] == 1
    assert stats["win_rate"] == pytest.approx(0.5, **APPROX)


def test_gross_profit_loss_and_net_pnl():
    report = _sequential_trades_report()
    stats = report["statistics"]
    assert stats["gross_profit_net"] == pytest.approx(
        EXP_TP_PNL_NET, **APPROX)
    assert stats["gross_loss_net"] == pytest.approx(
        -EXP_SL_PNL_NET, **APPROX)
    expected_net = EXP_SL_PNL_NET + EXP_TP_PNL_NET
    assert stats["total_pnl_net"] == pytest.approx(expected_net, **APPROX)
    # Денежная сверка: стартовый кэш - финальный кэш == -total_pnl_net.
    assert 100000.0 - report["account"]["final_cash"] == pytest.approx(
        -expected_net, **APPROX)


def test_profit_factor_definition():
    report = _sequential_trades_report()
    stats = report["statistics"]
    expected_pf = stats["gross_profit_net"] / stats["gross_loss_net"]
    assert stats["profit_factor"] == pytest.approx(expected_pf, **APPROX)
    assert stats["profit_factor_note"] == \
        "PROFIT_FACTOR_GROSS_PROFIT_OVER_GROSS_LOSS"


def test_average_win_loss_and_expectancy():
    report = _sequential_trades_report()
    stats = report["statistics"]
    assert stats["average_win_net"] == pytest.approx(
        EXP_TP_PNL_NET, **APPROX)          # одна прибыльная сделка
    assert stats["average_loss_net"] == pytest.approx(
        EXP_SL_PNL_NET, **APPROX)          # одна убыточная (отрицательное)
    # Expectancy = средний PnL на сделку (average_trade_pnl_net).
    expected_total = EXP_SL_PNL_NET + EXP_TP_PNL_NET
    assert stats["average_trade_pnl_net"] == pytest.approx(
        expected_total / 2, **APPROX)


def test_commission_and_execution_costs():
    report = _sequential_trades_report()
    costs = report["costs"]
    # 4 операции: вход 1, выход 1 (SL), вход 2, выход 2 (TP).
    expected_commission = (EXP_ENTRY_COMMISSION + EXP_SL_COMMISSION
                           + EXP_ENTRY_COMMISSION + EXP_TP_COMMISSION)
    expected_adverse = (EXP_ENTRY_ADVERSE + EXP_SL_ADVERSE
                        + EXP_ENTRY_ADVERSE + EXP_TP_ADVERSE)
    assert costs["total_commission"] == pytest.approx(
        expected_commission, **APPROX)
    assert costs["total_adverse_slippage_cost"] == pytest.approx(
        expected_adverse, **APPROX)
    assert costs["total_slippage_cost"] == pytest.approx(
        expected_adverse, **APPROX)   # совместимость Stage E
    # В сценарии благоприятных улучшений нет (TP-выход не гэповый).
    assert costs["total_favorable_price_improvement"] == 0.0
    # TOTAL_EXECUTION_COST = TOTAL_COMMISSION + TOTAL_ADVERSE_SLIPPAGE.
    assert costs["total_execution_cost"] == pytest.approx(
        expected_commission + expected_adverse, **APPROX)
    # Индивидуальные комиссии сделок в trade-записях.
    trade1, trade2 = report["trades"]
    assert trade1["entry_commission"] == pytest.approx(
        EXP_ENTRY_COMMISSION, **APPROX)
    assert trade1["exit_commission"] == pytest.approx(
        EXP_SL_COMMISSION, **APPROX)
    assert trade2["exit_commission"] == pytest.approx(
        EXP_TP_COMMISSION, **APPROX)


def test_max_drawdown_consistent_with_equity_curve():
    report = _sequential_trades_report()
    curve = report["equity_curve"]
    assert len(curve) == len(SCENARIO_CANDLES)
    # Независимый пересчёт максимума просадки по кривой капитала.
    peak = None
    max_dd = 0.0
    for row in curve:
        equity = row["equity"]
        peak = equity if peak is None else max(peak, equity)
        dd = (peak - equity) / peak * 100.0 if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
        assert row["drawdown_pct"] == pytest.approx(dd, rel=1e-9, abs=1e-9)
    assert report["account"]["max_drawdown_pct"] == pytest.approx(
        max_dd, rel=1e-9, abs=1e-9)
    assert report["account"]["max_drawdown_pct"] >= 0.0
    # peak_equity согласован с кривой.
    assert report["account"]["peak_equity"] == pytest.approx(
        max(r["equity"] for r in curve), **APPROX)


def test_equity_curve_position_flags():
    report = _sequential_trades_report()
    flags = [row["position_open"] for row in report["equity_curve"]]
    # Позиция открыта после входа 1 (свеча 1) и закрыта SL на свече 2;
    # снова открыта после входа 2 (свеча 3) и закрыта TP на свече 4.
    assert flags == [False, True, False, False, False]
    # Финальное состояние: позиции нет, equity == cash.
    assert report["account"]["open_position_at_end"] is None
    assert report["account"]["final_equity"] == pytest.approx(
        report["account"]["final_cash"], **APPROX)


def test_buy_and_hold_return():
    report = _sequential_trades_report()
    candles = make_candles(SCENARIO_CANDLES)
    expected = (candles[-1].close - candles[0].close) \
        / candles[0].close * 100.0
    assert report["account"]["buy_hold_price_return_pct"] == pytest.approx(
        expected, **APPROX)
    assert report["account"]["total_return_pct"] == pytest.approx(
        (report["account"]["final_equity"] - 100000.0)
        / 100000.0 * 100.0, **APPROX)


def test_unsupported_metrics_documented_not_fabricated():
    """Метрики, ОТСУТСТВУЮЩИЕ в отчёте движка, НЕ подменяются
    приблизительными значениями (ТЗ §9): ключей exposure и
    average holding time в отчёте НЕТ — это ЗАФИКСИРОВАННОЕ
    ограничение (см. STAGE_F_REPORTING_AUDIT.md,
    STAGE_F_KNOWN_LIMITATIONS.md)."""
    report = _sequential_trades_report()
    flat_keys = set(report.keys())
    assert "exposure" not in flat_keys
    assert "average_holding_time" not in flat_keys
    assert "exposure" not in report["account"]
    assert "average_holding_time" not in report["statistics"]
    assert "expectancy" not in report["statistics"]  # есть только
    # average_trade_pnl_net (математически тождественен expectancy)


def test_statistics_key_set_exact():
    """Точная карта метрик, поддерживаемых движком (для
    STAGE_F_REPORTING_AUDIT.md): набор ключей statistics стабилен."""
    report = _sequential_trades_report()
    assert set(report["statistics"].keys()) == {
        "total_trades", "winning_trades", "losing_trades", "win_rate",
        "gross_profit_net", "gross_loss_net", "profit_factor",
        "profit_factor_note", "average_win_net", "average_loss_net",
        "average_trade_pnl_net", "total_pnl_net",
    }
    assert set(report["costs"].keys()) == {
        "total_commission", "total_slippage_cost",
        "total_adverse_slippage_cost",
        "total_favorable_price_improvement", "total_execution_cost",
        "total_execution_cost_definition",
    }
    assert set(report["account"].keys()) == {
        "initial_cash", "final_cash", "final_equity", "total_return_pct",
        "buy_hold_price_return_pct", "max_drawdown_pct", "peak_equity",
        "open_position_at_end",
    }


def test_report_is_self_hashing_deterministic():
    report = _sequential_trades_report()
    # report_sha256 присутствует и воспроизводим (проверено в
    # reproducibility); здесь — структурные инварианты схемы.
    assert report["report_schema"] == "samsung_v4_stage_e_report_v1"
    assert report["metadata"]["engine_version"] == \
        "historical_engine_stage_e_v1"
    assert report["execution_model"]["signal_moment"] == \
        "close_of_candle_i"
    assert report["execution_model"]["execution_moment"] == \
        "open_of_candle_i_plus_1"
    assert report["execution_model"]["stop_model"] == \
        "intra_candle_conservative_sl_before_tp"
    assert report["execution_model"]["sl_tp_same_candle_policy"] == \
        "STOP_LOSS_PRIORITIZED_FLAGGED"
    assert "TOTAL_EXECUTION_COST = TOTAL_COMMISSION" in \
        report["costs"]["total_execution_cost_definition"]

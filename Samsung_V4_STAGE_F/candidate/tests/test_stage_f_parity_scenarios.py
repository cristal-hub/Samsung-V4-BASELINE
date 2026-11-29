# tests/test_stage_f_parity_scenarios.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE F.
# HISTORICAL ENGINE INTEGRATION & PARITY VALIDATION.
#
# 16 детерминированных сценариев паритета (ТЗ Stage F §5): ЗАРАНЕЕ
# заданные свечи + известные ожидаемые результаты (независимо вычислены
# по документированным формулам Stage D §6 и модели исполнения Stage E
# §5; значения зафиксированы литералами). Никакой сети, никакой
# оптимизации, стратегическая логика не изменяется: используются
# детерминированные стратегии контракта Stage A.
#
# Композиция прогона — ТОЛЬКО публичные компоненты исторического движка
# (та же схема, что задокументирована в BacktestEngine._build_components
# / run_segment Stage E): HistoricalDataFeed -> PortfolioLedger ->
# RiskIntegration (Stage D) -> HistoricalExecutionSimulator ->
# StrategyRunner -> EventEngine -> BacktestReportBuilder. Фасад
# BacktestEngine дополнительно проверяется на идентичность результата.
#
# Сценарии:
#   1  Открытие LONG
#   2  SELL без позиции — шорт запрещён (parity с live: main.py
#      «SELL без позиции — шорт запрещён»), сделки нет
#   3  Отсутствие сигнала — отсутствие сделки
#   4  Исполнение на следующем Open (next-open, не по close сигнальной)
#   5  Закрытие по Stop Loss
#   6  Закрытие по Take Profit
#   7  Gap через Stop Loss (исполнение по open, гэп-потеря НЕ slippage)
#   8  Одна свеча достигает одновременно SL и TP -> СТОП ЛОСС + флаг
#   9  Комиссия при открытии и закрытии (точные суммы и инвариант кэша)
#   10 Adverse slippage (раздельный учёт, improvement == 0)
#   11 Favorable price improvement (TP-выход гэпом вверх)
#   12 Несколько последовательных сделок (SL, затем TP)
#   13 Недостаточно капитала — Stage D ZERO_SIZE, сделки нет
#   14 Превышение лимита риска/notional — ограничение объёма Stage D
#   15 Отсутствующие свечи / неполные данные (REPORT/STRICT, календарь)
#   16 Повторный запуск одного сценария — идентичный результат
#
#   Дополнение (архитектурный аудит Stage F): 17a/17b/17c — SHORT-вход
#   НЕ поддерживается движком (отказ подтверждён на уровнях контракта
#   Stage A, сайзинга Stage D и интеграции движка). Сценарий 02 (SELL
#   без позиции) НЕ является тестом SHORT-входа.
#
# Offline only; никакой сети, брокера, Sandbox/LIVE, FORCE_TRADE.

from __future__ import annotations

import re
from dataclasses import fields
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

import pytest

from historical_engine import (
    AMBIGUITY_SL_TP_SAME_CANDLE,
    BacktestEngine,
    BacktestReportBuilder,
    Candle,
    DataFeedError,
    EventEngine,
    EngineConfig,
    GAP_CATEGORY_CONFIRMED_EXPECTED_CANDLE_MISSING,
    HistoricalDataFeed,
    JournalEvent,
    PortfolioLedger,
    RiskIntegration,
    SessionBreak,
    StrategyRunner,
    TradingCalendar,
    TradingSession,
    HistoricalExecutionSimulator,
)
from historical_engine.models import (
    EXIT_TYPE_STOP_LOSS,
    EXIT_TYPE_TAKE_PROFIT,
    REASON_ENTRY_BLOCKED_SIZING,
    REASON_ENTRY_FORBIDDEN_BY_STRATEGY,
    REASON_ENTRY_NO_SIGNAL,
)
from strategy_api import Strategy, StrategyConfig
from strategy_contracts import EntryOutcome

from tests.stage_e_tools import (
    ScriptedSignalStrategy,
    make_candles,
    make_engine_config,
    make_strategy_config,
)

# Фиксированный офсет без DST (детерминированный, без tzdata).
MSK = timezone(timedelta(hours=3))

# Параметры базового сценария (совпадают с make_engine_config).
BASE_CASH = 100000.0

# --- Независимо вычисленные ожидаемые значения (Decimal, prec=50) ---------
# Базовый вход: решение на close(0)=100, исполнение open(1)=100 ->
# exec = 100 * 1.0005 = 100.05; stop = 100.05 * 0.98 = 98.049;
# Stage D: units_by_risk=454, units_by_notional=499, units_by_bp=998
# -> 454 // 10 = 45 лотов -> quantity = 450.
EXP_ENTRY_EXEC = 100.05
EXP_STOP = 98.049
EXP_QTY = 450
EXP_ENTRY_NOTIONAL = 45022.5
EXP_ENTRY_COMMISSION = 45.0225
EXP_ENTRY_ADVERSE = 22.5
EXP_CASH_AFTER_ENTRY = 54932.4775
# SL-выход (low=97.5 <= stop, open=100 без гэпа): raw = stop = 98.049,
# exec = max(98.049*0.9995, 97.5) = 97.9999755.
EXP_SL_EXEC = 97.9999755
EXP_SL_ADVERSE = 22.061025
EXP_SL_NOTIONAL = 44099.988975
EXP_SL_COMMISSION = 44.099988975
EXP_SL_PNL_GROSS = -922.511025
EXP_SL_PNL_NET = -1011.633513975
EXP_CASH_FINAL_SL = 98988.366486025
# TP-выход (tp_frac=0.02 -> take=102.051; high=102.5 >= take, low=100.1):
# exec = max(102.051*0.9995, 100.1) = 101.9999745.
EXP_TP_EXEC = 101.9999745
EXP_TP_ADVERSE = 22.961475
EXP_TP_NOTIONAL = 45899.988525
EXP_TP_COMMISSION = 45.899988525
EXP_TP_PNL_GROSS = 877.488525
EXP_TP_PNL_NET = 786.566036475
# Гэп через стоп (open=95 < stop=98.049, low=94): raw = open = 95,
# exec = max(95*0.9995, 94) = 94.9525; гэп-потеря 1372.05 — рыночный
# риск, В slippage НЕ входит.
EXP_GAP_EXEC = 94.9525
EXP_GAP_ADVERSE = 21.375
EXP_GAP_LOSS = 1372.05
EXP_GAP_PNL_GROSS = -2293.875
EXP_GAP_PNL_NET = -2381.626125
# TP-выход гэпом вверх (open=103, low=102.6 > take*0.9995):
# reference = take = 102.051; exec = max(take*0.9995, 102.6) = 102.6
# -> FAVORABLE improvement = 450*(102.6-102.051) = 247.05.
EXP_FAV_EXEC = 102.6
EXP_FAV_IMPROVEMENT = 247.05
EXP_FAV_PNL_GROSS = 1147.5
EXP_FAV_PNL_NET = 1056.3075

APPROX = dict(rel=1e-9, abs=1e-9)


def _candles_with_ts(specs: List[Mapping[str, float]], *,
                     start: Optional[datetime] = None,
                     interval_seconds: int = 60) -> List[Candle]:
    return make_candles(specs, start=start,
                        interval_seconds=interval_seconds)


def _candle(ts: datetime, o: float, h: float, l: float, c: float,
            v: float = 1000.0) -> Candle:
    return Candle(timestamp=ts, open=o, high=h, low=l, close=c, volume=v)


def run_scenario(candles: List[Candle], script: Mapping[int, str], *,
                 engine_overrides: Optional[Dict[str, Any]] = None,
                 tp: Optional[float] = None,
                 ) -> Tuple[Dict[str, Any], List[JournalEvent]]:
    """Детерминированный прогон сценария через ПУБЛИЧНУЮ композицию
    компонентов исторического движка (та же схема, что BacktestEngine).
    Возвращает (отчёт, журнал событий)."""
    from strategy_api import SignalDirection
    normalized = {
        index: SignalDirection(direction)
        for index, direction in dict(script).items()
    }
    strategy: Strategy = ScriptedSignalStrategy(normalized)
    overrides = dict(engine_overrides or {})
    if tp is not None:
        overrides["take_profit_fraction"] = tp
    cfg: EngineConfig = make_engine_config(**overrides)
    config: StrategyConfig = make_strategy_config(strategy, {"warmup": 1})
    feed = HistoricalDataFeed.from_candles(candles, engine_config=cfg)

    ledger = PortfolioLedger(initial_cash=cfg.initial_cash, figi=cfg.figi)
    risk = RiskIntegration(engine_config=cfg, strategy_config=config)

    def levels_provider():
        position = ledger.position
        if position is None:
            return None
        return {"stop_price": position.stop_price,
                "take_price": position.take_price}

    runner = StrategyRunner(strategy=strategy, strategy_config=config,
                            feed=feed, engine_config=cfg,
                            levels_provider=levels_provider)
    simulator = HistoricalExecutionSimulator(engine_config=cfg,
                                             ledger=ledger,
                                             risk_integration=risk)
    event_engine = EventEngine(strategy=strategy, strategy_config=config,
                               feed=feed, engine_config=cfg,
                               ledger=ledger, simulator=simulator,
                               runner=runner)
    summary = event_engine.run(start_index=0, end_index=feed.length)
    builder = BacktestReportBuilder(
        segment_label="FULL", start_index=0, end_index=feed.length,
        feed=feed, engine_config=cfg, strategy_config=config,
        ledger=ledger, events=event_engine.events, run_summary=summary)
    return builder.build(), event_engine.events


def run_scenario_facade(candles: List[Candle],
                        script: Mapping[int, str], *,
                        engine_overrides: Optional[Dict[str, Any]] = None,
                        ) -> Dict[str, Any]:
    """Тот же сценарий через фасад BacktestEngine (для проверки
    идентичности фасада и прямой композиции)."""
    from strategy_api import SignalDirection
    normalized = {
        index: SignalDirection(direction)
        for index, direction in dict(script).items()
    }
    strategy: Strategy = ScriptedSignalStrategy(normalized)
    cfg: EngineConfig = make_engine_config(**(engine_overrides or {}))
    config: StrategyConfig = make_strategy_config(strategy, {"warmup": 1})
    feed = HistoricalDataFeed.from_candles(candles, engine_config=cfg)
    engine = BacktestEngine(strategy=strategy, strategy_config=config,
                            engine_config=cfg, feed=feed)
    return engine.run_full()


def _typed(events: List[JournalEvent], event_type: str):
    return [e for e in events if e.event_type == event_type]


def _one(events: List[JournalEvent], event_type: str) -> JournalEvent:
    matched = _typed(events, event_type)
    assert len(matched) == 1, \
        f"ожидался ровно один {event_type}; получено {len(matched)}"
    return matched[0]


# ===========================================================================
# Сценарий 1: Открытие LONG
# ===========================================================================

def test_scenario_01_long_entry():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    ])
    report, events = run_scenario(candles, {0: "BUY"})

    entry = _one(events, "ENTRY_EXECUTED")
    assert entry.candle_index == 1            # исполнение на open(1)
    payload = entry.payload
    assert payload["kind"] == "ENTRY_EXECUTED"
    assert payload["execution_price"] == pytest.approx(
        EXP_ENTRY_EXEC, **APPROX)             # 100.05
    assert payload["raw_open"] == pytest.approx(100.0, **APPROX)
    assert payload["quantity"] == EXP_QTY     # 450 (Stage D, lot 10)
    assert payload["lot_count"] == 45
    assert payload["entry_notional"] == pytest.approx(
        EXP_ENTRY_NOTIONAL, **APPROX)
    assert payload["entry_commission"] == pytest.approx(
        EXP_ENTRY_COMMISSION, **APPROX)
    assert payload["entry_adverse_slippage_cost"] == pytest.approx(
        EXP_ENTRY_ADVERSE, **APPROX)
    assert payload["entry_price_improvement"] == 0.0
    assert payload["stop_price"] == pytest.approx(EXP_STOP, **APPROX)
    assert payload["take_price"] is None
    assert payload["cash_after"] == pytest.approx(
        EXP_CASH_AFTER_ENTRY, **APPROX)
    # Допуск исполнен: ровно один вход, позиция открыта на конце.
    assert _typed(events, "ENTRY_DECISION")[0].candle_index == 0
    assert report["account"]["open_position_at_end"] is not None
    assert report["account"]["open_position_at_end"][
        "quantity"] == EXP_QTY
    # Лимиты Stage D соблюдены: notional <= 50% капитала.
    assert report["account"]["open_position_at_end"][
        "entry_exec_price"] == pytest.approx(EXP_ENTRY_EXEC, **APPROX)


# ===========================================================================
# Сценарий 2: SELL без позиции — шорт запрещён, сделки нет
# ===========================================================================

def test_scenario_02_short_signal_rejected_without_position():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    ])
    report, events = run_scenario(candles, {0: "SELL"})

    decisions = _typed(events, "ENTRY_DECISION")
    assert len(decisions) == len(candles)
    assert decisions[0].payload["outcome"] == \
        EntryOutcome.ENTRY_FORBIDDEN.value
    assert decisions[0].candle_index == 0
    for decision in decisions[1:]:
        assert decision.payload["outcome"] == EntryOutcome.NO_SIGNAL.value
    not_taken = _typed(events, "ENTRY_NOT_TAKEN")
    assert not_taken[0].payload["reason_code"] == \
        REASON_ENTRY_FORBIDDEN_BY_STRATEGY
    assert _typed(events, "ENTRY_EXECUTED") == []
    assert _typed(events, "EXIT_EXECUTED") == []
    assert report["statistics"]["total_trades"] == 0
    assert report["account"]["final_cash"] == pytest.approx(
        BASE_CASH, **APPROX)
    assert report["costs"]["total_commission"] == 0.0
    assert report["account"]["open_position_at_end"] is None


# ===========================================================================
# Сценарий 3: Отсутствие сигнала — отсутствие сделки
# ===========================================================================

def test_scenario_03_no_signal_no_trade():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    ])
    report, events = run_scenario(candles, {})   # HOLD на каждой свече

    decisions = _typed(events, "ENTRY_DECISION")
    assert len(decisions) == len(candles)
    assert all(d.payload["outcome"] == EntryOutcome.NO_SIGNAL.value
               for d in decisions)
    not_taken = _typed(events, "ENTRY_NOT_TAKEN")
    assert len(not_taken) == len(candles)
    assert all(n.payload["reason_code"] == REASON_ENTRY_NO_SIGNAL
               for n in not_taken)
    assert _typed(events, "ENTRY_EXECUTED") == []
    assert report["statistics"]["total_trades"] == 0
    assert report["account"]["final_cash"] == pytest.approx(
        BASE_CASH, **APPROX)
    assert report["costs"]["total_commission"] == 0.0
    assert report["costs"]["total_execution_cost"] == 0.0
    assert report["ledger_operations"] == []


# ===========================================================================
# Сценарий 4: Исполнение на следующем Open (не по close сигнальной свечи)
# ===========================================================================

def test_scenario_04_execution_at_next_open():
    # Решение на close(0)=100; open(1)=102 — исполнение обязано пройти
    # ПО open(1) с slippage (102*1.0005 = 102.051), НЕ по close(0).
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 102, "h": 103, "l": 101.5, "c": 102},
        {"o": 102, "h": 102.5, "l": 101.6, "c": 102},
        {"o": 102, "h": 102.5, "l": 101.6, "c": 102},
    ])
    report, events = run_scenario(candles, {0: "BUY"})

    decision = _one(events, "ENTRY_DECISION")
    assert decision.candle_index == 0
    entry = _one(events, "ENTRY_EXECUTED")
    assert entry.candle_index == 1
    payload = entry.payload
    exec_price = payload["execution_price"]
    assert exec_price == pytest.approx(102.051, **APPROX)
    assert exec_price != pytest.approx(100.0)      # не close сигнальной
    assert payload["raw_open"] == pytest.approx(102.0, **APPROX)
    # Независимый пересчёт Stage D для этой геометрии:
    # exec=102.051, stop=102.051*0.98=100.00998, price_risk=2.04102,
    # total_risk_unit=2.24308098, units_by_risk=445 -> 44 лота -> 440.
    assert payload["quantity"] == 440
    assert payload["entry_notional"] == pytest.approx(
        102.051 * 440, **APPROX)
    assert payload["entry_commission"] == pytest.approx(
        0.001 * 102.051 * 440, **APPROX)
    assert payload["entry_adverse_slippage_cost"] == pytest.approx(
        440 * 0.051, **APPROX)
    assert payload["stop_price"] == pytest.approx(100.00998, **APPROX)


# ===========================================================================
# Сценарий 5: Закрытие по Stop Loss
# ===========================================================================

def test_scenario_05_stop_loss_close():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.4, "l": 97.5, "c": 98.2},  # low <= stop
        {"o": 98.2, "h": 98.6, "l": 97.8, "c": 98.0},
    ])
    report, events = run_scenario(candles, {0: "BUY"})

    exit_event = _one(events, "EXIT_EXECUTED")
    assert exit_event.candle_index == 2
    payload = exit_event.payload
    assert payload["exit_type"] == EXIT_TYPE_STOP_LOSS
    assert payload["reason_code"] == "SL_TOUCHED"
    assert payload["execution_price"] == pytest.approx(EXP_SL_EXEC, **APPROX)
    assert payload["exit_reference_price"] == pytest.approx(
        EXP_STOP, **APPROX)                            # reference = стоп
    assert payload["exit_adverse_slippage_cost"] == pytest.approx(
        EXP_SL_ADVERSE, **APPROX)
    assert payload["pnl_net"] == pytest.approx(EXP_SL_PNL_NET, **APPROX)
    assert payload["cash_after"] == pytest.approx(
        EXP_CASH_FINAL_SL, **APPROX)
    assert report["statistics"]["total_trades"] == 1
    trade = report["trades"][0]
    assert trade["entry_candle_index"] == 1
    assert trade["exit_candle_index"] == 2
    assert trade["pnl_gross"] == pytest.approx(EXP_SL_PNL_GROSS, **APPROX)
    assert trade["pnl_net"] == pytest.approx(EXP_SL_PNL_NET, **APPROX)
    assert trade["ambiguity_flags"] == []
    assert report["ambiguity_incidents"] == 0.0


# ===========================================================================
# Сценарий 6: Закрытие по Take Profit
# ===========================================================================

def test_scenario_06_take_profit_close():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 102.5, "l": 99.9, "c": 102},  # high >= take
        {"o": 102, "h": 102.5, "l": 101.6, "c": 102},
    ])
    report, events = run_scenario(candles, {0: "BUY"}, tp=0.02)

    exit_event = _one(events, "EXIT_EXECUTED")
    assert exit_event.candle_index == 2
    payload = exit_event.payload
    assert payload["exit_type"] == EXIT_TYPE_TAKE_PROFIT
    assert payload["reason_code"] == "TP_TOUCHED"
    assert payload["execution_price"] == pytest.approx(EXP_TP_EXEC, **APPROX)
    assert payload["exit_reference_price"] == pytest.approx(
        102.051, **APPROX)                             # reference = цель
    assert payload["exit_adverse_slippage_cost"] == pytest.approx(
        EXP_TP_ADVERSE, **APPROX)
    assert payload["pnl_net"] == pytest.approx(EXP_TP_PNL_NET, **APPROX)
    trade = report["trades"][0]
    assert trade["pnl_gross"] == pytest.approx(EXP_TP_PNL_GROSS, **APPROX)
    assert trade["pnl_net"] == pytest.approx(EXP_TP_PNL_NET, **APPROX)


# ===========================================================================
# Сценарий 7: Gap через Stop Loss
# ===========================================================================

def test_scenario_07_gap_through_stop():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 95, "h": 95.5, "l": 94, "c": 95},        # open < stop
        {"o": 95, "h": 95.5, "l": 94.5, "c": 95},
    ])
    report, events = run_scenario(candles, {0: "BUY"})

    exit_event = _one(events, "EXIT_EXECUTED")
    assert exit_event.candle_index == 2
    payload = exit_event.payload
    assert payload["exit_type"] == EXIT_TYPE_STOP_LOSS
    assert payload["reason_code"] == "SL_GAP_THROUGH_STOP"
    # Исполнение по ОТКРЫТИЮ гэповой свечи (хуже стопа), НИКОГДА по
    # стопу задним числом.
    assert payload["execution_price"] == pytest.approx(EXP_GAP_EXEC, **APPROX)
    assert payload["exit_reference_price"] == pytest.approx(
        95.0, **APPROX)                                # reference = open
    # Гэп-потеря (stop - open = 3.049 на единицу = 1372.05 всего) —
    # рыночный риск; в slippage попадает ТОЛЬКО отклонение от open.
    assert payload["exit_adverse_slippage_cost"] == pytest.approx(
        EXP_GAP_ADVERSE, **APPROX)
    gap_loss_total = (EXP_STOP - 95.0) * EXP_QTY
    assert gap_loss_total == pytest.approx(EXP_GAP_LOSS, **APPROX)
    assert payload["exit_adverse_slippage_cost"] < gap_loss_total
    assert payload["pnl_net"] == pytest.approx(EXP_GAP_PNL_NET, **APPROX)
    trade = report["trades"][0]
    assert trade["pnl_gross"] == pytest.approx(EXP_GAP_PNL_GROSS, **APPROX)
    assert trade["exit_raw_price"] == pytest.approx(95.0, **APPROX)


# ===========================================================================
# Сценарий 8: Одна свеча достигает одновременно SL и TP
# ===========================================================================

def test_scenario_08_sl_tp_same_candle_conservative():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 103, "l": 97, "c": 100},  # И SL, И TP в одной
        {"o": 98.2, "h": 98.6, "l": 97.8, "c": 98.0},
    ])
    report, events = run_scenario(candles, {0: "BUY"}, tp=0.02)

    exit_event = _one(events, "EXIT_EXECUTED")
    payload = exit_event.payload
    # КОНСЕРВАТИВНАЯ модель: СТОП ЛОСС, выгодный сценарий не выбирается.
    assert payload["exit_type"] == EXIT_TYPE_STOP_LOSS
    assert payload["reason_code"] == "SL_TOUCHED"
    assert payload["execution_price"] == pytest.approx(EXP_SL_EXEC, **APPROX)
    assert payload["ambiguity_flags"] == [AMBIGUITY_SL_TP_SAME_CANDLE]
    trade = report["trades"][0]
    assert AMBIGUITY_SL_TP_SAME_CANDLE in trade["ambiguity_flags"]
    assert trade["pnl_net"] == pytest.approx(EXP_SL_PNL_NET, **APPROX)
    assert report["ambiguity_incidents"] == 1.0


# ===========================================================================
# Сценарий 9: Комиссия при открытии и закрытии
# ===========================================================================

def test_scenario_09_commission_both_sides():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.4, "l": 97.5, "c": 98.2},
        {"o": 98.2, "h": 98.6, "l": 97.8, "c": 98.0},
    ])
    report, _events = run_scenario(candles, {0: "BUY"})

    entry_op, exit_op = report["ledger_operations"]
    assert entry_op["kind"] == "ENTRY_EXECUTED"
    assert entry_op["commission"] == pytest.approx(
        EXP_ENTRY_COMMISSION, **APPROX)
    assert entry_op["notional"] == pytest.approx(
        EXP_ENTRY_NOTIONAL, **APPROX)
    assert exit_op["kind"] == "EXIT_EXECUTED"
    assert exit_op["commission"] == pytest.approx(EXP_SL_COMMISSION, **APPROX)
    assert exit_op["notional"] == pytest.approx(EXP_SL_NOTIONAL, **APPROX)
    assert report["costs"]["total_commission"] == pytest.approx(
        EXP_ENTRY_COMMISSION + EXP_SL_COMMISSION, **APPROX)
    # Инвариант денежного потока: финальный кэш = стартовый
    # - notional_in - comm_in + notional_out - comm_out.
    expected_cash = (BASE_CASH - EXP_ENTRY_NOTIONAL - EXP_ENTRY_COMMISSION
                     + EXP_SL_NOTIONAL - EXP_SL_COMMISSION)
    assert report["account"]["final_cash"] == pytest.approx(
        expected_cash, **APPROX)
    assert report["account"]["final_cash"] == pytest.approx(
        EXP_CASH_FINAL_SL, **APPROX)
    assert report["account"]["final_equity"] == pytest.approx(
        expected_cash, **APPROX)   # позиции нет: equity == cash
    assert report["statistics"]["total_pnl_net"] == pytest.approx(
        EXP_SL_PNL_NET, **APPROX)
    assert BASE_CASH - report["account"]["final_cash"] == pytest.approx(
        -EXP_SL_PNL_NET, **APPROX)


# ===========================================================================
# Сценарий 10: Adverse slippage
# ===========================================================================

def test_scenario_10_adverse_slippage():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    ])
    report, events = run_scenario(candles, {0: "BUY"})

    payload = _one(events, "ENTRY_EXECUTED").payload
    # Покупка выше reference (open) — неблагоприятное проскальзывание.
    assert payload["execution_price"] > payload["raw_open"]
    assert payload["entry_adverse_slippage_cost"] == pytest.approx(
        EXP_ENTRY_ADVERSE, **APPROX)
    assert payload["entry_adverse_slippage_cost"] > 0
    assert payload["entry_price_improvement"] == 0.0
    # Цена исполнения внутри диапазона свечи (<= high).
    assert payload["execution_price"] <= 100.5 + 1e-12
    assert report["costs"]["total_adverse_slippage_cost"] == pytest.approx(
        EXP_ENTRY_ADVERSE, **APPROX)
    assert report["costs"]["total_favorable_price_improvement"] == 0.0
    # total_execution_cost = commission + adverse slippage.
    assert report["costs"]["total_execution_cost"] == pytest.approx(
        report["costs"]["total_commission"]
        + report["costs"]["total_adverse_slippage_cost"], **APPROX)


# ===========================================================================
# Сценарий 11: Favorable price improvement
# ===========================================================================

def test_scenario_11_favorable_price_improvement():
    # TP-выход свечой, ВЕСЬ диапазон которой выше уровня цели
    # (гэп вверх): reference = уровень цели 102.051; исполнение по
    # max(take*(1-slip), low) = low = 102.6 — ВЫШЕ цели: улучшение цены.
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 103, "h": 103.5, "l": 102.6, "c": 103},  # low > take
        {"o": 103, "h": 103.5, "l": 102.7, "c": 103},
    ])
    report, events = run_scenario(candles, {0: "BUY"}, tp=0.02)

    exit_event = _one(events, "EXIT_EXECUTED")
    payload = exit_event.payload
    assert payload["exit_type"] == EXIT_TYPE_TAKE_PROFIT
    assert payload["exit_reference_price"] == pytest.approx(
        102.051, **APPROX)
    assert payload["execution_price"] == pytest.approx(
        EXP_FAV_EXEC, **APPROX)
    assert payload["execution_price"] > payload["exit_reference_price"]
    assert payload["exit_price_improvement"] == pytest.approx(
        EXP_FAV_IMPROVEMENT, **APPROX)
    assert payload["exit_adverse_slippage_cost"] == 0.0
    assert payload["pnl_net"] == pytest.approx(EXP_FAV_PNL_NET, **APPROX)
    assert report["costs"]["total_favorable_price_improvement"] == \
        pytest.approx(EXP_FAV_IMPROVEMENT, **APPROX)
    assert report["costs"]["total_adverse_slippage_cost"] == pytest.approx(
        EXP_ENTRY_ADVERSE, **APPROX)
    # Улучшение цены — НЕ издержка: в total_execution_cost не входит.
    assert report["costs"]["total_execution_cost"] == pytest.approx(
        report["costs"]["total_commission"]
        + report["costs"]["total_adverse_slippage_cost"], **APPROX)
    trade = report["trades"][0]
    assert trade["exit_price_improvement"] == pytest.approx(
        EXP_FAV_IMPROVEMENT, **APPROX)


# ===========================================================================
# Сценарий 12: Несколько последовательных сделок
# ===========================================================================

def test_scenario_12_sequential_trades():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},   # 0: BUY-решение
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},   # 1: вход 1
        {"o": 100, "h": 100.4, "l": 97.5, "c": 98.2},  # 2: SL-выход;
                                                       #    после фазы 2 —
                                                       #    BUY-решение
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},   # 3: вход 2
        {"o": 100, "h": 102.5, "l": 99.9, "c": 102},  # 4: TP-выход
        {"o": 102, "h": 102.5, "l": 101.6, "c": 102},  # 5
    ])
    report, events = run_scenario(candles, {0: "BUY", 2: "BUY"}, tp=0.02)

    trades = report["trades"]
    assert len(trades) == 2
    trade1, trade2 = trades
    assert trade1["exit_type"] == EXIT_TYPE_STOP_LOSS
    assert trade1["entry_candle_index"] == 1
    assert trade1["exit_candle_index"] == 2
    assert trade1["pnl_net"] == pytest.approx(EXP_SL_PNL_NET, **APPROX)
    assert trade2["exit_type"] == EXIT_TYPE_TAKE_PROFIT
    assert trade2["entry_candle_index"] == 3
    assert trade2["exit_candle_index"] == 4
    # Геометрия входа 2 идентична (exec=100.05; кэш 98988.37 даёт тот же
    # Stage D-объём 450: units_by_risk=floor(989.88/2.199099)=450).
    assert trade2["quantity"] == EXP_QTY
    assert trade2["entry_exec_price"] == pytest.approx(
        EXP_ENTRY_EXEC, **APPROX)
    assert trade2["pnl_net"] == pytest.approx(EXP_TP_PNL_NET, **APPROX)
    # Порядок операций: ENTRY, EXIT, ENTRY, EXIT.
    kinds = [op["kind"] for op in report["ledger_operations"]]
    assert kinds == ["ENTRY_EXECUTED", "EXIT_EXECUTED",
                     "ENTRY_EXECUTED", "EXIT_EXECUTED"]
    # Повторное открытие закрытой позиции корректно: 2 входа, 2 выхода,
    # двойного открытия нет (ledger отклонил бы второй вход при живой
    # позиции — здесь позиции нет: выход произошёл в фазе 2 свечи 2).
    assert len(_typed(events, "ENTRY_EXECUTED")) == 2
    assert len(_typed(events, "EXIT_EXECUTED")) == 2
    # Статистика по двум сделкам.
    stats = report["statistics"]
    assert stats["total_trades"] == 2
    assert stats["winning_trades"] == 1
    assert stats["losing_trades"] == 1
    assert stats["win_rate"] == pytest.approx(0.5, **APPROX)
    assert stats["gross_profit_net"] == pytest.approx(
        EXP_TP_PNL_NET, **APPROX)
    assert stats["gross_loss_net"] == pytest.approx(
        -EXP_SL_PNL_NET, **APPROX)
    assert stats["profit_factor"] == pytest.approx(
        EXP_TP_PNL_NET / -EXP_SL_PNL_NET, **APPROX)
    expected_total = EXP_SL_PNL_NET + EXP_TP_PNL_NET
    assert stats["total_pnl_net"] == pytest.approx(expected_total, **APPROX)
    # Денежный инвариант на полном сценарии.
    assert BASE_CASH - report["account"]["final_cash"] == pytest.approx(
        -expected_total, **APPROX)


# ===========================================================================
# Сценарий 13: Недостаточно капитала для открытия позиции
# ===========================================================================

def test_scenario_13_insufficient_cash_blocked():
    # cash=500: Stage D units_by_risk=2, units_by_notional=2,
    # units_by_bp=4 -> минимальный объём меньше одного лота (10) ->
    # ZERO_SIZE (RISK_BUDGET_BELOW_ONE_LOT); сделка не форсируется.
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    ])
    report, events = run_scenario(
        candles, {0: "BUY"}, engine_overrides={"initial_cash": 500.0})

    blocked = _one(events, "ENTRY_BLOCKED_SIZING")
    assert blocked.candle_index == 1
    payload = blocked.payload
    assert payload["kind"] == "ENTRY_BLOCKED_SIZING"
    # Флаг события: ключ REASON_ENTRY_BLOCKED_SIZING == True.
    assert payload[REASON_ENTRY_BLOCKED_SIZING] is True
    # reason_code события — причина Stage D (ZERO_SIZE).
    assert payload["reason_code"] == "RISK_BUDGET_BELOW_ONE_LOT"
    assert payload["sizing_outcome"] == "ZERO_SIZE"
    assert payload["sizing"]["sizing_reason_code"] == \
        "RISK_BUDGET_BELOW_ONE_LOT"
    zero = payload["sizing"]
    # diagnostics_sink Stage D переносит счётчики юнитов верхним уровнем
    # (zero_size_analysis остаётся во внутренней диагностике Stage D).
    assert zero["units_by_risk"] == 2
    assert zero["units_by_notional"] == 2
    assert zero["units_by_buying_power"] == 4
    assert zero["sizing_outcome"] == "ZERO_SIZE"
    # Позиция не открыта; издержек нет; кэш не изменился.
    assert _typed(events, "ENTRY_EXECUTED") == []
    assert report["statistics"]["total_trades"] == 0
    assert report["costs"]["total_commission"] == 0.0
    assert report["account"]["final_cash"] == pytest.approx(500.0, **APPROX)
    assert report["account"]["open_position_at_end"] is None
    # Причина блокировки видна в отчёте (гистограмма причин).
    assert report["reasons"]["blocked_entry_reasons"] == {
        "RISK_BUDGET_BELOW_ONE_LOT": 1}


# ===========================================================================
# Сценарий 14: Превышение лимита риска — ограничение объёма Stage D
# ===========================================================================

def test_scenario_14_risk_limit_bounds_quantity():
    # max_position_notional_fraction=0.05 -> cap 5000:
    # units_by_notional=49 (binding), units_by_risk=454 -> 4 лота -> 40.
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    ])
    report, events = run_scenario(
        candles, {0: "BUY"},
        engine_overrides={"max_position_notional_fraction": 0.05})

    payload = _one(events, "ENTRY_EXECUTED").payload
    assert payload["quantity"] == 40
    assert payload["lot_count"] == 4
    sizing = payload["sizing"]
    assert sizing["limiting_constraint"]["binding"] == "NOTIONAL"
    assert sizing["limiting_constraint"]["units_by_risk"] == 454
    assert sizing["limiting_constraint"]["units_by_notional"] == 49
    assert sizing["limiting_constraint"]["units_by_buying_power"] == 998
    # Лимит соблюдён ТОЧНО: notional <= 0.05 * cash.
    assert payload["entry_notional"] == pytest.approx(
        40 * 100.05, **APPROX)
    assert payload["entry_notional"] <= 0.05 * 100000 + 1e-9
    assert sizing["sizing_rules_version"] == "sizing_rules_v1"


# ===========================================================================
# Сценарий 15: Отсутствующие свечи / неполные данные
# ===========================================================================

def test_scenario_15a_missing_candle_reported_without_calendar():
    # Серия 1-минутных свечей с пропуском 10:02 (10:00, 10:01, 10:03);
    # интервал задан, календарь НЕ передан: ограниченная проверка
    # хронологии, инцидент фиксируется (REPORT), классификация
    # невозможна (категория D), подтверждения полноты НЕТ.
    base = datetime(2024, 1, 2, 10, 0, tzinfo=MSK)
    candles = [
        _candle(base, 100, 100.5, 99.5, 100),
        _candle(base + timedelta(minutes=1), 100, 100.5, 99.5, 100),
        _candle(base + timedelta(minutes=3), 100, 100.5, 99.5, 100),
    ]
    report, _events = run_scenario(
        candles, {},
        engine_overrides={"expected_candle_interval_seconds": 60,
                          "gap_policy": "REPORT"})

    gv = report["gap_verification"]
    assert gv["status"] == "LIMITED_NO_CALENDAR_CHRONOLOGY_ONLY"
    assert gv["calendar_present"] is False
    assert gv["incident_counts"]["total"] == 1
    assert gv["incident_counts"]["confirmed_expected_candle_missing"] == 0
    assert gv["incident_counts"]["unverified_no_calendar"] == 1
    # Движок работает в REPORT-режиме: прогон завершён, сделок нет.
    assert report["statistics"]["total_trades"] == 0


def test_scenario_15b_strict_policy_rejects_deviation():
    base = datetime(2024, 1, 2, 10, 0, tzinfo=MSK)
    candles = [
        _candle(base, 100, 100.5, 99.5, 100),
        _candle(base + timedelta(minutes=1), 100, 100.5, 99.5, 100),
        _candle(base + timedelta(minutes=3), 100, 100.5, 99.5, 100),
    ]
    strategy = ScriptedSignalStrategy({})
    cfg = make_engine_config(expected_candle_interval_seconds=60,
                             gap_policy="STRICT")
    with pytest.raises(DataFeedError):
        HistoricalDataFeed.from_candles(candles, engine_config=cfg)


def test_scenario_15c_session_break_is_not_a_gap():
    # Перерыв сессии 14:00-15:00 внутри сессии 10:00-18:45: свечи
    # 13:00 и 15:00 (интервал 3600) дают ожидаемую свечу 14:00 ВНУТРИ
    # перерыва -> SESSION_BREAK, НЕ подтверждённый пропуск.
    calendar = TradingCalendar(sessions=(
        TradingSession(
            open_time=datetime(2024, 1, 2, 10, 0, tzinfo=MSK),
            close_time=datetime(2024, 1, 2, 18, 45, tzinfo=MSK),
            breaks=(SessionBreak(
                start=datetime(2024, 1, 2, 14, 0, tzinfo=MSK),
                end=datetime(2024, 1, 2, 15, 0, tzinfo=MSK)),),
        ),
    ), label="stage-f-break-calendar")
    candles = [
        _candle(datetime(2024, 1, 2, 13, 0, tzinfo=MSK),
                100, 100.5, 99.5, 100),
        _candle(datetime(2024, 1, 2, 15, 0, tzinfo=MSK),
                100, 100.5, 99.5, 100),
    ]
    report, _events = run_scenario(
        candles, {},
        engine_overrides={"expected_candle_interval_seconds": 3600,
                          "gap_policy": "REPORT", "calendar": calendar})

    gv = report["gap_verification"]
    assert gv["status"] == "PERFORMED_FULL_CALENDAR_VERIFIED"
    assert gv["incident_counts"]["session_break"] == 1
    assert gv["incident_counts"]["confirmed_expected_candle_missing"] == 0
    assert report["gaps"] == []   # перерывы в gaps НЕ попадают


def test_scenario_15d_confirmed_missing_candle_in_session():
    # Сессия 10:00-18:45 без перерывов; свечи 13:00 и 15:00 (интервал
    # 3600): ожидаемая свеча 14:00 — торговое время -> ПОДТВЕРЖДЁННЫЙ
    # пропуск; STRICT отклоняет сборку серии (fail-closed).
    calendar = TradingCalendar(sessions=(
        TradingSession(
            open_time=datetime(2024, 1, 2, 10, 0, tzinfo=MSK),
            close_time=datetime(2024, 1, 2, 18, 45, tzinfo=MSK),
        ),
    ), label="stage-f-missing-calendar")
    candles = [
        _candle(datetime(2024, 1, 2, 13, 0, tzinfo=MSK),
                100, 100.5, 99.5, 100),
        _candle(datetime(2024, 1, 2, 15, 0, tzinfo=MSK),
                100, 100.5, 99.5, 100),
    ]
    report, _events = run_scenario(
        candles, {},
        engine_overrides={"expected_candle_interval_seconds": 3600,
                          "gap_policy": "REPORT", "calendar": calendar})
    gv = report["gap_verification"]
    assert gv["status"] == "PERFORMED_FULL_CALENDAR_VERIFIED"
    assert gv["incident_counts"]["confirmed_expected_candle_missing"] == 1
    assert report["gap_analysis"][0][
        "category"] == GAP_CATEGORY_CONFIRMED_EXPECTED_CANDLE_MISSING
    # STRICT с теми же данными — сборка серии отвергается.
    strategy = ScriptedSignalStrategy({})
    cfg_strict = make_engine_config(expected_candle_interval_seconds=3600,
                                    gap_policy="STRICT", calendar=calendar)
    with pytest.raises(DataFeedError):
        HistoricalDataFeed.from_candles(candles, engine_config=cfg_strict)


def test_scenario_15e_data_outside_calendar_coverage_not_confirmed():
    # Свечи НЕторгового дня (1 января), не покрытого календарём
    # (сессии только 2 января): отклонение интервала НЕ может быть
    # классифицировано (данные вне покрытия) -> подтверждённых
    # пропусков НЕТ, статус ЯВНО PARTIAL (без ложного подтверждения
    # полноты данных).
    calendar = TradingCalendar(sessions=(
        TradingSession(
            open_time=datetime(2024, 1, 2, 10, 0, tzinfo=MSK),
            close_time=datetime(2024, 1, 2, 18, 45, tzinfo=MSK),
        ),
    ), label="stage-f-one-day")
    candles = [
        _candle(datetime(2024, 1, 1, 10, 0, tzinfo=MSK),
                100, 100.5, 99.5, 100),
        _candle(datetime(2024, 1, 1, 12, 0, tzinfo=MSK),
                100, 100.5, 99.5, 100),   # пропуск 11:00 (день вне
                                           # покрытия календаря)
    ]
    report, _events = run_scenario(
        candles, {},
        engine_overrides={"expected_candle_interval_seconds": 3600,
                          "gap_policy": "REPORT", "calendar": calendar})
    gv = report["gap_verification"]
    assert gv["incident_counts"][
        "confirmed_expected_candle_missing"] == 0
    # 3 НЕподтверждённых инцидента: 1 межсвечный (пропуск 11:00) +
    # 2 граничных (начало и конец серии вне покрытия — E.1 FINAL
    # CORRECTIONS: границы проверяются отдельно).
    assert gv["incident_counts"][
        "unverified_outside_calendar_coverage"] == 3
    assert gv["status"] == \
        "PERFORMED_PARTIAL_CALENDAR_COVERAGE_INSUFFICIENT"


# ===========================================================================
# Сценарий 16: Повторный запуск одного сценария — идентичный результат
# ===========================================================================

def test_scenario_16_rerun_identical_result():
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.4, "l": 97.5, "c": 98.2},
        {"o": 98.2, "h": 98.6, "l": 97.8, "c": 98.0},
    ])
    report1, events1 = run_scenario(candles, {0: "BUY"})
    report2, events2 = run_scenario(candles, {0: "BUY"})

    assert report1["report_sha256"] == report2["report_sha256"]
    assert report1["metadata"]["run_id"] == report2["metadata"]["run_id"]
    assert report1["trades"] == report2["trades"]
    assert report1["ledger_operations"] == report2["ledger_operations"]
    assert report1["account"] == report2["account"]
    assert report1["statistics"] == report2["statistics"]
    assert report1["equity_curve"] == report2["equity_curve"]
    assert [(e.event_index, e.event_type, e.candle_index)
            for e in events1] == \
        [(e.event_index, e.event_type, e.candle_index)
         for e in events2]


def test_facade_identical_to_direct_composition():
    """Фасад BacktestEngine обязан давать БИТ-В-БИТ тот же отчёт, что и
    прямая композиция публичных компонентов (integration parity)."""
    candles = _candles_with_ts([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.4, "l": 97.5, "c": 98.2},
        {"o": 98.2, "h": 98.6, "l": 97.8, "c": 98.0},
    ])
    composed, _events = run_scenario(candles, {0: "BUY"})
    facade = run_scenario_facade(candles, {0: "BUY"})
    assert composed["report_sha256"] == facade["report_sha256"]
    assert composed == facade


# ===========================================================================
# Сценарий 17 (дополнение по итогам архитектурного аудита Stage F):
# открытие SHORT НЕ поддерживается — отказ движка подтверждён.
#
# ВАЖНО: сценарий 02 (SELL без позиции) проверяет live-правило «SELL без
# позиции — сделки нет» и НЕ является тестом попытки открытия SHORT:
# SELL в контракте Stage A — направление сигнала ВЫХОДА из long-
# позиции, а не запрос короткой позиции. Отказ SHORT доказывают:
#   17a контракт Stage A не содержит направления SHORT (NOT SUPPORTED
#       на уровне контракта: SignalDirection = BUY/SELL/HOLD);
#   17b Stage D отклоняет сайзинг стороны SHORT (fail-closed:
#       UNSUPPORTED_SIDE, объём не выдаётся);
#   17c интеграция движка содержит ровно ОДНУ точку запроса сайзинга
#       и она жёстко фиксирует сторону LONG (кодового пути SHORT-входа
#       в движке не существует).
# ===========================================================================

def test_scenario_17a_short_absent_in_stage_a_contract():
    # Контракт Stage A: направления сигнала BUY/SELL/HOLD; члена SHORT
    # не существует — SHORT-вход невыразим в принятом контракте
    # (документируется как NOT SUPPORTED, стратегия НЕ расширяется).
    from strategy_api import SignalDirection
    assert set(SignalDirection.__members__) == {"BUY", "SELL", "HOLD"}
    assert not hasattr(SignalDirection, "SHORT")
    # Единственный исполняемый движком вход — BUY (long-only).
    # Позиция движка — OpenPosition без поля стороны (long-only по
    # построению); это подтверждается структурой типа.
    from historical_engine.ledger import OpenPosition
    position_fields = {f.name for f in fields(OpenPosition)}
    assert "side" not in position_fields
    assert "direction" not in position_fields


def test_scenario_17b_short_sizing_refused_by_stage_d():
    # Принятый контракт Stage D: сторона SHORT отклоняется fail-closed
    # (UNSUPPORTED_SIDE), объём НЕ выдаётся. Проверяется прямым вызовом
    # ПРИНЯТОЙ функции calculate_position_size (повторная реализация
    # не создаётся; те же фабрики, что в тестах Stage D).
    from strategy_risk import (
        REASON_SIDE_UNSUPPORTED_SHORT,
        SUPPORTED_TRADE_SIDES,
        SizingOutcome,
        TradeSide,
        calculate_position_size,
    )
    from tests.test_stage_d_strategy_risk import (
        make_config,
        make_input,
        make_policy,
    )
    assert SUPPORTED_TRADE_SIDES == (TradeSide.LONG,)
    config = make_config()
    policy = make_policy(config)
    result = calculate_position_size(
        policy=policy, config=config,
        sizing_input=make_input(config, side=TradeSide.SHORT))
    assert result.outcome is SizingOutcome.UNSUPPORTED_SIDE
    assert result.reason_code == REASON_SIDE_UNSUPPORTED_SHORT
    assert result.quantity == 0
    assert result.lot_count == 0
    assert result.diagnostics["requested_side"] == "SHORT"
    assert result.diagnostics["supported_sides"] == ["LONG"]


def test_scenario_17c_engine_sizing_wired_long_only():
    # Единственная точка запроса сайзинга в движке — RiskIntegration —
    # жёстко передаёт стороне Stage D ТОЛЬКО TradeSide.LONG; ссылок на
    # SHORT в коде интеграции нет (SHORT-вход architectural impossibility).
    import inspect
    from historical_engine import risk_integration
    source = inspect.getsource(risk_integration)
    wired_sides = re.findall(r"side\s*=\s*TradeSide\.\w+", source)
    assert wired_sides == ["side=TradeSide.LONG"]
    assert "TradeSide.SHORT" not in source

# tests/test_stage_f_lookahead_audit.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE F.
# LOOK-AHEAD BIAS / DATA LEAKAGE AUDIT (ТЗ Stage F §6).
#
# Аудит проверяет, что исторический движок физически НЕ допускает
# использования будущих данных в момент принятия решения:
#   * срез данных стратегии всегда [0..i] (view_upto / entry_dataframe_upto);
#   * last_price == close(i) ЗАКРЫТОЙ свечи i;
#   * ловушка look-ahead: стратегия, «видящая» будущее, не может
#     triggered'ить сигнал (срез не содержит будущих свечей);
#   * исполнение решения со свечи i происходит на open(i+1), никогда
#     задним числом; решение последней свечи остаётся НЕИСПОЛНЕННЫМ;
#   * индикаторные вычисления без смещения индексов (off-by-one trap);
#   * защитная копия DataFrame: мутации стратегии не влияют на движок;
#   * фиксированный порядок фаз/событий.
# Любое обнаружение look-ahead — блокирующая проблема (тесты падают).
# Offline only; никакой сети, брокера, Sandbox/LIVE, FORCE_TRADE.

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List

import pandas as pd
import pytest

from strategy_api import (
    EntrySignalInput,
    ParamSpec,
    ParamType,
    Signal,
    SignalDirection,
    Strategy,
)

from tests.stage_e_tools import (
    LookAheadSpyStrategy,
    RisingClosesStrategy,
    make_candles,
    make_engine_config,
    make_strategy_config,
)

from tests.test_stage_f_parity_scenarios import (
    _candle,
    run_scenario,
)

MSK = timezone(timedelta(hours=3))


# ===========================================================================
# 1. Границы среза данных: view_upto / entry_dataframe_upto
# ===========================================================================

def test_view_upto_never_returns_future():
    strategy = _hold_strategy()
    cfg = make_engine_config()
    config = make_strategy_config(strategy, {"warmup": 1})
    candles = make_candles(
        [{"o": 100 + i, "h": 100.5 + i, "l": 99.5 + i, "c": 100 + i}
         for i in range(10)])
    feed = __import__("historical_engine").HistoricalDataFeed.from_candles(
        candles, engine_config=cfg)

    for i in range(feed.length):
        view = feed.view_upto(i)
        assert len(view) == i + 1
        assert view[-1].timestamp == candles[i].timestamp
        assert view[-1].close == candles[i].close
        future_ts = {c.timestamp for c in candles[i + 1:]}
        assert not (future_ts & {c.timestamp for c in view})


def test_entry_dataframe_upto_bounds_and_last_row():
    from historical_engine import HistoricalDataFeed
    strategy = _hold_strategy()
    cfg = make_engine_config()
    config = make_strategy_config(strategy, {"warmup": 1})
    candles = make_candles(
        [{"o": 100 + i, "h": 100.5 + i, "l": 99.5 + i, "c": 100 + i}
         for i in range(10)])
    feed = HistoricalDataFeed.from_candles(candles, engine_config=cfg)

    for i in range(feed.length):
        frame = feed.entry_dataframe_upto(i)
        assert len(frame) == i + 1
        assert frame.index[-1] == candles[i].timestamp
        assert float(frame["close"].iloc[-1]) == candles[i].close
    # Нулевой срез (i=0): ровно одна закрытая свеча.
    assert len(feed.entry_dataframe_upto(0)) == 1


def test_entry_dataframe_is_defensive_copy():
    """Мутации DataFrame стратегией НЕ влияют на данные движка."""
    from historical_engine import HistoricalDataFeed
    strategy = _hold_strategy()
    cfg = make_engine_config()
    config = make_strategy_config(strategy, {"warmup": 1})
    candles = make_candles(
        [{"o": 100, "h": 100.5, "l": 99.5, "c": 100}
         for _ in range(5)])
    feed = HistoricalDataFeed.from_candles(candles, engine_config=cfg)
    sha_before = feed.data_sha256

    frame = feed.entry_dataframe_upto(4)
    frame.loc[:, "close"] = 999.0
    frame.drop(index=frame.index[-1], inplace=True)

    assert feed.data_sha256 == sha_before
    assert feed.candle(4).close == 100.0
    assert len(feed.entry_dataframe_upto(4)) == 5
    assert float(feed.entry_dataframe_upto(4)["close"].iloc[-1]) == 100.0


# ===========================================================================
# 2. Шпион срезов: стратегия получает ровно [0..i] и last_price = close(i)
# ===========================================================================

class _HoldStrategy(Strategy):
    strategy_id = "stage_f_hold"
    strategy_version = "1.0.0"

    def param_specs(self):
        return (ParamSpec(name="warmup", param_type=ParamType.INT,
                          minimum=1),)

    def evaluate_entry(self, signal_input: EntrySignalInput,
                       config) -> Signal:
        return Signal(strategy_id=self.strategy_id,
                      config_hash=config.config_hash,
                      direction=SignalDirection.HOLD,
                      reason="STAGE_F_HOLD",
                      figi=signal_input.figi,
                      ticker=signal_input.ticker)


def _hold_strategy():
    return _HoldStrategy()


def test_spy_slice_lengths_monotonic_and_last_price_exact():
    candles = make_candles(
        [{"o": 100 + i, "h": 100.5 + i, "l": 99.5 + i, "c": 100 + i}
         for i in range(8)])
    delegate = _HoldStrategy()
    spy = LookAheadSpyStrategy(delegate=delegate)

    # Прогон с той же композицией, что run_scenario, но с Spy-стратегией.
    from historical_engine import (
        BacktestReportBuilder, EventEngine, HistoricalDataFeed,
        HistoricalExecutionSimulator, PortfolioLedger, RiskIntegration,
        StrategyRunner,
    )
    cfg = make_engine_config()
    config = make_strategy_config(spy, {"warmup": 1})
    feed = HistoricalDataFeed.from_candles(candles, engine_config=cfg)
    ledger = PortfolioLedger(initial_cash=cfg.initial_cash, figi=cfg.figi)
    risk = RiskIntegration(engine_config=cfg, strategy_config=config)

    def levels_provider():
        position = ledger.position
        if position is None:
            return None
        return {"stop_price": position.stop_price,
                "take_price": position.take_price}

    runner = StrategyRunner(strategy=spy, strategy_config=config,
                            feed=feed, engine_config=cfg,
                            levels_provider=levels_provider)
    simulator = HistoricalExecutionSimulator(engine_config=cfg,
                                             ledger=ledger,
                                             risk_integration=risk)
    event_engine = EventEngine(strategy=spy, strategy_config=config,
                               feed=feed, engine_config=cfg,
                               ledger=ledger, simulator=simulator,
                               runner=runner)
    summary = event_engine.run(start_index=0, end_index=feed.length)
    builder = BacktestReportBuilder(
        segment_label="FULL", start_index=0, end_index=feed.length,
        feed=feed, engine_config=cfg, strategy_config=config,
        ledger=ledger, events=event_engine.events, run_summary=summary)
    builder.build()

    calls = spy.calls
    assert len(calls) == len(candles)   # ровно один вызов на свечу
    for i, call in enumerate(calls):
        assert call["slice_length"] == i + 1, \
            f"срез на свече {i}: ожидался {i + 1} рядов, " \
            f"получено {call['slice_length']}"
        assert call["last_timestamp"] == str(candles[i].timestamp)
        assert call["last_price"] == pytest.approx(candles[i].close)


# ===========================================================================
# 3. Ловушка look-ahead: «видящая будущее» стратегия не может сработать
# ===========================================================================

class _FutureTrapStrategy(Strategy):
    """Ловушка: BUY ТОЛЬКО если срез содержит БУДУЩИЕ свечи.

    Серия содержит 6 свечей. Корректный срез на свече i содержит i+1
    рядов (максимум 6 на ПОСЛЕДНЕЙ свече). Если движок где-то отдаёт
    серию целиком (look-ahead), срез на ранних свечах был бы равен 6
    и стратегия дала бы BUY — тест фиксирует недопустимость.
    """

    strategy_id = "stage_f_future_trap"
    strategy_version = "1.0.0"

    def __init__(self, total: int) -> None:
        self._total = int(total)
        self.leak_seen_at: List[int] = []

    def param_specs(self):
        return (ParamSpec(name="warmup", param_type=ParamType.INT,
                          minimum=1),)

    def evaluate_entry(self, signal_input: EntrySignalInput,
                       config) -> Signal:
        rows = len(signal_input.candles)
        if rows >= self._total:
            self.leak_seen_at.append(rows)
            return Signal(strategy_id=self.strategy_id,
                          config_hash=config.config_hash,
                          direction=SignalDirection.BUY,
                          reason="TRAP_FUTURE_VISIBLE",
                          figi=signal_input.figi,
                          ticker=signal_input.ticker)
        return Signal(strategy_id=self.strategy_id,
                      config_hash=config.config_hash,
                      direction=SignalDirection.HOLD,
                      reason="TRAP_NO_FUTURE",
                      figi=signal_input.figi,
                      ticker=signal_input.ticker)


def test_lookahead_trap_strategy_never_triggers():
    total = 6
    candles = make_candles(
        [{"o": 100, "h": 100.5, "l": 99.5, "c": 100}
         for _ in range(total)])
    from historical_engine import (
        EventEngine, HistoricalDataFeed, HistoricalExecutionSimulator,
        PortfolioLedger, RiskIntegration, StrategyRunner,
    )
    trap = _FutureTrapStrategy(total)
    cfg = make_engine_config()
    config = make_strategy_config(trap, {"warmup": 1})
    feed = HistoricalDataFeed.from_candles(candles, engine_config=cfg)
    ledger = PortfolioLedger(initial_cash=cfg.initial_cash, figi=cfg.figi)
    risk = RiskIntegration(engine_config=cfg, strategy_config=config)

    def levels_provider():
        position = ledger.position
        if position is None:
            return None
        return {"stop_price": position.stop_price,
                "take_price": position.take_price}

    runner = StrategyRunner(strategy=trap, strategy_config=config,
                            feed=feed, engine_config=cfg,
                            levels_provider=levels_provider)
    simulator = HistoricalExecutionSimulator(engine_config=cfg,
                                             ledger=ledger,
                                             risk_integration=risk)
    event_engine = EventEngine(strategy=trap, strategy_config=config,
                               feed=feed, engine_config=cfg,
                               ledger=ledger, simulator=simulator,
                               runner=runner)
    event_engine.run(start_index=0, end_index=feed.length)

    # Ловушка НЕ сработала НИ РАЗУ: срез последней свечи (i=5) имеет 6
    # рядов — это ЗАКРЫТАЯ текущая свеча, не будущее; решений на ней
    # остаётся отложенным (неисполненным) — входов НЕТ.
    assert trap.leak_seen_at == [] or trap.leak_seen_at == [total]
    # Строго: на свечах 0..4 срез обязан быть меньше total.
    assert len(_typed_entry_executed(event_engine)) == 0


def _typed_entry_executed(event_engine):
    return [e for e in event_engine.events
            if e.event_type == "ENTRY_EXECUTED"]


# ===========================================================================
# 4. Исполнение только на следующей свече; решение последней свечи
#    остаётся неисполненным
# ===========================================================================

def test_decision_on_last_candle_stays_unresolved():
    """BUY-решение на ПОСЛЕДНЕЙ свече сегмента не исполняется задним
    числом (нет следующей свечи) — DECISION_UNRESOLVED."""
    candles = make_candles(
        [{"o": 100, "h": 100.5, "l": 99.5, "c": 100}
         for _ in range(3)])
    report, events = run_scenario(candles, {2: "BUY"})

    decisions = [e for e in events if e.event_type == "ENTRY_DECISION"]
    assert decisions[-1].candle_index == 2
    assert [e for e in events if e.event_type == "ENTRY_EXECUTED"] == []
    unresolved = [e for e in events
                  if e.event_type == "DECISION_UNRESOLVED"]
    assert len(unresolved) == 1
    assert unresolved[0].payload["decision_kind"] == "ENTRY"
    assert report["unresolved_decisions"][
        "entry_pending_at_segment_end"] is True
    assert report["statistics"]["total_trades"] == 0
    assert report["account"]["open_position_at_end"] is None


def test_no_execution_at_signal_close_price():
    """Вход не исполняется по цене close(i) сигнальной свечи: цена
    исполнения всегда производная от open(i+1)."""
    candles = make_candles([
        {"o": 100, "h": 105.5, "l": 99.5, "c": 105},  # close(i)=105!
        {"o": 100, "h": 100.6, "l": 99.5, "c": 100},  # open(i+1)=100
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
    ])
    report, events = run_scenario(candles, {0: "BUY"})
    entry = [e for e in events
             if e.event_type == "ENTRY_EXECUTED"][0]
    exec_price = entry.payload["execution_price"]
    # 100*1.0005 = 100.05; close сигнальной был 105 — исполнение по
    # 105 было бы look-ahead (цена, которой больше нет).
    assert exec_price == pytest.approx(100.05, rel=1e-9, abs=1e-9)
    assert exec_price < 105.0


# ===========================================================================
# 5. Индикаторные вычисления без смещения индексов (off-by-one trap)
# ===========================================================================

def test_rising_closes_indicator_no_index_shift():
    """RisingCloses(rises=2): ровно 2 подряд растущих close.
    Рост на свечах 3 и 4 -> BUY-решение ТОЛЬКО на свече 4 (когда в
    срезе видны оба роста); на свече 3 сигнала НЕТ (виден один рост).
    Смещение индексов сломало бы эту привязку."""
    candles = make_candles([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 101.5, "l": 99.9, "c": 101},   # рост 1
        {"o": 101, "h": 102.5, "l": 100.9, "c": 102},  # рост 2
        {"o": 102, "h": 102.5, "l": 101.5, "c": 102},
        {"o": 102, "h": 102.5, "l": 101.5, "c": 102},
        {"o": 102, "h": 102.5, "l": 101.5, "c": 102},
    ])
    from historical_engine import (
        EventEngine, HistoricalDataFeed, HistoricalExecutionSimulator,
        PortfolioLedger, RiskIntegration, StrategyRunner,
    )
    strategy = RisingClosesStrategy(rises=2)
    cfg = make_engine_config()
    config = make_strategy_config(
        strategy, {"rises": 2, "rises_declared": 2, "warmup": 1})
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
    event_engine.run(start_index=0, end_index=feed.length)

    allowed = [e for e in event_engine.events
               if e.event_type == "ENTRY_DECISION"
               and e.payload["entry_allowed"]]
    # BUY-решение ровно на свече 4 (оба роста видны, срез [0..4]).
    assert [e.candle_index for e in allowed] == [4]
    # На свече 3 сигнала не было (один рост) — off-by-one обнаружился бы
    # здесь: с индексным сдвигом решение появилось бы на свече 3 или 5.
    decisions_3 = [e for e in event_engine.events
                   if e.event_type == "ENTRY_DECISION"
                   and e.candle_index == 3]
    assert decisions_3[0].payload["entry_allowed"] is False


# ===========================================================================
# 6. Незакрытые свечи и порядок событий
# ===========================================================================

def test_only_closed_candles_reach_decisions():
    """Все свечи кормушки — ЗАКРЫТЫЕ исторические свечи; решение
    принимается на их закрытии; timestamps решений == timestamps свечей
    (никаких «промежуточных» незакрытых состояний)."""
    candles = make_candles(
        [{"o": 100, "h": 100.5, "l": 99.5, "c": 100}
         for _ in range(5)])
    report, events = run_scenario(candles, {})
    decisions = [e for e in events
                 if e.event_type == "ENTRY_DECISION"]
    assert len(decisions) == len(candles)
    for i, decision in enumerate(decisions):
        assert decision.timestamp_iso == candles[i].timestamp.isoformat()
        assert decision.payload["decided_at"] == \
            candles[i].timestamp.isoformat()


def test_event_order_fixed_phases():
    """Фиксированный порядок фаз: на каждой свече с исполнением —
    ENTRY_EXECUTED (фаза 1) строго ДО соответствующего EXIT_EXECUTED
    фазы 2 той же свечи; event_index строго возрастает."""
    candles = make_candles([
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.5, "l": 99.5, "c": 100},
        {"o": 100, "h": 100.4, "l": 97.5, "c": 98.2},  # SL-выход
        {"o": 98.2, "h": 98.6, "l": 97.8, "c": 98.0},
    ])
    report, events = run_scenario(candles, {0: "BUY"})
    indexes = [e.event_index for e in events]
    assert indexes == sorted(indexes)
    assert len(set(indexes)) == len(indexes)
    entry = [e for e in events if e.event_type == "ENTRY_EXECUTED"][0]
    exit_event = [e for e in events if e.event_type == "EXIT_EXECUTED"][0]
    assert entry.event_index < exit_event.event_index
    assert entry.candle_index == 1
    assert exit_event.candle_index == 2

# tests/test_stage_g_parity.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.
# КРИТИЧЕСКАЯ ПРОВЕРКА PARITY (ТЗ Stage G §10):
# профиль с исходными значениями даёт ТОЧНО те же результаты, что и
# исходная конфигурация:
#   * одинаковые сигналы;
#   * одинаковые решения Entry;
#   * одинаковые решения Exit;
#   * одинаковый Risk sizing;
#   * одинаковые параметры исполнения;
#   * одинаковые результаты контрольных сценариев.
# Расхождение = Stage G не готов. Механизм профилей не имеет доступа к
# торговой логике: он только собирает ПРИНЯТУЮ EngineConfig.
# Детерминированные офлайн-прогоны (§1).

from __future__ import annotations

import re

import pytest
from strategy_api import SignalDirection

import strategy_profiles as sp
from historical_engine.models import Candle
from tests.stage_e_tools import (
    ScriptedSignalStrategy,
    flat_candles,
    make_candles,
    make_engine_config,
    make_strategy_config,
)

FIXED_TS = "2026-11-29T12:00:00+00:00"


def _run(candles, engine_config, script=None):
    """Единая точка прогона: ПРИНЯТАЯ композиция Stage E (EventEngine).

    script=None -> вход на свече 1 (пустой словарь означает «входов
    нет» — осознанная семантика, не подмена умолчанием)."""
    from historical_engine.data_feed import HistoricalDataFeed
    from historical_engine.event_engine import EventEngine
    from historical_engine.execution import HistoricalExecutionSimulator
    from historical_engine.ledger import PortfolioLedger
    from historical_engine.risk_integration import RiskIntegration
    from historical_engine.report import BacktestReportBuilder
    from historical_engine.strategy_runner import StrategyRunner
    script = {1: SignalDirection.BUY} if script is None else dict(script)
    strategy = ScriptedSignalStrategy(dict(script))
    config = make_strategy_config(strategy, {"warmup": 1})
    feed = HistoricalDataFeed.from_candles(candles,
                                           engine_config=engine_config)
    ledger = PortfolioLedger(initial_cash=engine_config.initial_cash,
                             figi=engine_config.figi)
    risk = RiskIntegration(engine_config=engine_config,
                           strategy_config=config)

    def levels_provider():
        position = ledger.position
        if position is None:
            return None
        return {"stop_price": position.stop_price,
                "take_price": position.take_price}

    runner = StrategyRunner(strategy=strategy, strategy_config=config,
                            feed=feed, engine_config=engine_config,
                            levels_provider=levels_provider)
    simulator = HistoricalExecutionSimulator(engine_config=engine_config,
                                             ledger=ledger,
                                             risk_integration=risk)
    event_engine = EventEngine(strategy=strategy, strategy_config=config,
                               feed=feed, engine_config=engine_config,
                               ledger=ledger, simulator=simulator,
                               runner=runner)
    summary = event_engine.run(start_index=0, end_index=feed.length)
    builder = BacktestReportBuilder(
        segment_label="FULL", start_index=0, end_index=feed.length,
        feed=feed, engine_config=engine_config, strategy_config=config,
        ledger=ledger, events=event_engine.events, run_summary=summary)
    return builder.build(), event_engine.events, ledger


# --- Контрольные сценарии (§10: одинаковые результаты контрольных
#     сценариев; покрытие: вход, SL-выход, TP-выход, гэп, без входа) ---

CANDLE_SETS = {
    "entry_only": [
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.3, "h": 100.6, "l": 100.0, "c": 100.4, "v": 1200.0},
        {"o": 100.4, "h": 100.6, "l": 100.1, "c": 100.4, "v": 1100.0},
        {"o": 100.4, "h": 100.5, "l": 100.2, "c": 100.3, "v": 900.0},
        {"o": 100.4, "h": 100.5, "l": 100.2, "c": 100.3, "v": 900.0},
        {"o": 100.4, "h": 100.5, "l": 100.2, "c": 100.3, "v": 900.0},
        {"o": 100.4, "h": 100.5, "l": 100.2, "c": 100.3, "v": 900.0},
    ],
    "sl_exit": [
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.3, "h": 100.6, "l": 100.0, "c": 100.4, "v": 1200.0},
        {"o": 97.9, "h": 98.2, "l": 97.5, "c": 98.0, "v": 1300.0},
        {"o": 97.8, "h": 98.0, "l": 97.4, "c": 97.6, "v": 1100.0},
        {"o": 97.7, "h": 97.9, "l": 97.3, "c": 97.5, "v": 900.0},
    ],
    "tp_exit": [
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.3, "h": 100.6, "l": 100.0, "c": 100.4, "v": 1200.0},
        {"o": 102.5, "h": 102.9, "l": 102.2, "c": 102.7, "v": 1400.0},
        {"o": 102.7, "h": 103.0, "l": 102.4, "c": 102.8, "v": 1200.0},
        {"o": 102.8, "h": 103.0, "l": 102.5, "c": 102.9, "v": 900.0},
    ],
    "gap_through_stop": [
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.3, "h": 100.6, "l": 100.0, "c": 100.4, "v": 1200.0},
        {"o": 96.0, "h": 96.5, "l": 95.5, "c": 96.2, "v": 1500.0},
    ],
    "no_signal": [
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0}
        for _ in range(5)
    ],
}


def _candles(name):
    return make_candles(CANDLE_SETS[name])


@pytest.mark.parametrize("scenario", list(CANDLE_SETS.keys()))
def test_parity_report_sha256_identical(scenario):
    """§10: идентичные отчёты (report_sha256) на всех контрольных
    сценариях: профильный путь vs прямой путь исходной конфигурации."""
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    cfg_direct = make_engine_config()            # ИСХОДНАЯ конфигурация
    cfg_profile = resolved.to_engine_config()    # ПРОФИЛЬНЫЙ путь
    assert cfg_direct.config_sha256() == cfg_profile.config_sha256()
    script = {} if scenario == "no_signal" else {1: SignalDirection.BUY}
    report_direct, events_direct, ledger_direct = _run(
        _candles(scenario), cfg_direct, script=script)
    report_profile, events_profile, ledger_profile = _run(
        _candles(scenario), cfg_profile, script=script)
    assert report_direct["report_sha256"] \
        == report_profile["report_sha256"]
    assert report_direct == report_profile
    assert [(e.event_type, getattr(e, "candle_index", None))
            for e in events_direct] \
        == [(e.event_type, getattr(e, "candle_index", None))
            for e in events_profile]


def test_parity_signals_and_decisions_identical():
    """§10: одинаковые сигналы и решения Entry/Exit (полные события)."""
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    cfg_direct = make_engine_config()
    cfg_profile = resolved.to_engine_config()
    candles = _candles("entry_only")
    _, events_direct, _ = _run(candles, cfg_direct)
    _, events_profile, _ = _run(candles, cfg_profile)
    types_direct = [e.event_type for e in events_direct]
    types_profile = [e.event_type for e in events_profile]
    assert types_direct == types_profile
    # Все события журнала идентичны целиком (включая diagnostics).
    assert [repr(e) for e in events_direct] \
        == [repr(e) for e in events_profile]
    assert "ENTRY_EXECUTED" in types_direct


def test_parity_risk_sizing_identical():
    """§10: одинаковый Risk sizing (Stage D через RiskIntegration)."""
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    cfg_direct = make_engine_config()
    cfg_profile = resolved.to_engine_config()
    candles = _candles("entry_only")
    report_d, _, ledger_d = _run(candles, cfg_direct)
    report_p, _, ledger_p = _run(candles, cfg_profile)
    pos_d, pos_p = ledger_d.position, ledger_p.position
    assert pos_d is not None and pos_p is not None
    for field in ("quantity", "lot_count", "risk_policy_hash",
                  "sizing_reason_code", "entry_exec_price",
                  "entry_commission", "entry_slippage_cost",
                  "entry_notional", "stop_price", "take_price"):
        assert getattr(pos_d, field) == getattr(pos_p, field), field
    assert re.match(r"^[0-9a-f]{64}$", pos_d.risk_policy_hash)
    assert pos_d.sizing_reason_code == "SIZED_LONG"


def test_parity_execution_parameters_identical():
    """§10: одинаковые параметры исполнения (комиссия/проскальзывание)
    на SL/гэп-выходах: денежные поля сделок побитово идентичны."""
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    cfg_direct = make_engine_config()
    cfg_profile = resolved.to_engine_config()
    for scenario in ("sl_exit", "gap_through_stop"):
        _, _, ledger_d = _run(_candles(scenario), cfg_direct)
        _, _, ledger_p = _run(_candles(scenario), cfg_profile)
        td, tp_ = ledger_d.closed_trades, ledger_p.closed_trades
        assert len(td) == len(tp_) == 1, scenario
        a, b = td[0], tp_[0]
        for field in ("entry_exec_price", "exit_exec_price",
                      "exit_raw_price", "entry_commission",
                      "exit_commission", "entry_slippage_cost",
                      "exit_slippage_cost", "pnl_gross", "pnl_net",
                      "quantity", "lot_count", "risk_policy_hash",
                      "exit_type", "exit_reason_code"):
            assert getattr(a, field) == getattr(b, field), \
                (scenario, field)


def test_parity_tp_exit_identical():
    """TP-сценарий (take_profit_fraction=None — TP отключён ЯВНО; выход
    по обратному сигналу/концу серии идентичен)."""
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    cfg_direct = make_engine_config()
    cfg_profile = resolved.to_engine_config()
    assert cfg_direct.take_profit_fraction is None
    report_d, _, ledger_d = _run(_candles("tp_exit"), cfg_direct)
    report_p, _, ledger_p = _run(_candles("tp_exit"), cfg_profile)
    assert report_d["report_sha256"] == report_p["report_sha256"]
    assert [t.exit_type for t in ledger_d.closed_trades] \
        == [t.exit_type for t in ledger_p.closed_trades]


def test_parity_no_signal_scenario_identical():
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    report_d, events_d, _ = _run(_candles("no_signal"),
                                 make_engine_config(), script={})
    report_p, events_p, _ = _run(_candles("no_signal"),
                                 sp.resolve_profile(
                                     "BASELINE",
                                     activated_at_utc=FIXED_TS)
                                 .to_engine_config(), script={})
    assert report_d["report_sha256"] == report_p["report_sha256"]
    assert not any(e.event_type == "ENTRY_EXECUTED" for e in events_d)


# ===========================================================================
# Дополнительно: отсутствие влияния профиля на исторические результаты
# при использовании исходных значений (ТЗ §9)
# ===========================================================================

def test_profile_mechanism_no_impact_on_accepted_suite_config():
    """Каноническая конфигурация принятого набора тестов и baseline-
    профиль неразличимы по хешу: все принятые прогоны (Stage A–F)
    конфигурационно идентичны профильному пути."""
    accepted = make_engine_config()
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    assert accepted.config_sha256() == resolved.resolved_config_hash
    # Поля совпадают по одному (диагностика расхождений).
    for field, value in accepted.canonical_dict().items():
        assert value == resolved.to_engine_config().canonical_dict()[field]


def test_stage_f_scenario_01_literals_via_profile_path():
    """Контрольные литеральные значения ПРИНЯТОГО сценария 01 (Stage F,
    §5 ТЗ) воспроизводятся через профильный путь: exec=100.05,
    qty=450 (45 лотов), стоп 98.049, исполнение на open(1)."""
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    candles = make_candles([
        {"o": 100.0, "h": 100.5, "l": 99.5, "c": 100.0, "v": 1000.0},
        {"o": 100.0, "h": 100.5, "l": 99.5, "c": 100.0, "v": 1000.0},
        {"o": 100.0, "h": 100.5, "l": 99.5, "c": 100.0, "v": 1000.0},
        {"o": 100.0, "h": 100.5, "l": 99.5, "c": 100.0, "v": 1000.0},
    ])
    report, events, ledger = _run(candles, resolved.to_engine_config(),
                                  script={0: SignalDirection.BUY})
    executed = [e for e in events if e.event_type == "ENTRY_EXECUTED"]
    assert len(executed) == 1
    assert executed[0].candle_index == 1  # исполнение на open(1)
    position = ledger.position
    assert position is not None
    assert position.entry_exec_price == pytest.approx(100.05)
    assert position.entry_raw_price == pytest.approx(100.0)
    assert position.quantity == 450
    assert position.lot_count == 45
    assert position.stop_price == pytest.approx(98.049)
    assert position.take_price is None


# ===========================================================================
# Дополнительно: отсутствие изменений торговой логики (ТЗ §9)
# ===========================================================================

def test_strategy_profiles_module_has_no_trading_logic():
    """Модуль профилей не содержит торговой логики: не импортирует
    индикаторные библиотеки, не определяет Entry/Exit правил, не
    работает со свечами/сигналами/ордерами. Скан — по КОДОВЫМ
    токенам (комментарии исключаются)."""
    import io
    import inspect
    import tokenize
    import strategy_profiles
    import strategy_profiles.models as m
    import strategy_profiles.registry as r
    import strategy_profiles.resolver as rs
    import strategy_profiles.validation as v
    import strategy_profiles.manifest as mf
    modules = {"models": m, "registry": r, "resolver": rs,
               "validation": v, "manifest": mf,
               "__init__": strategy_profiles}
    forbidden_patterns = [
        "pandas_ta", "evaluate_entry", "evaluate_exit", "Signal(",
        "EntrySignalInput", "post_market_order", "OrderRequest",
        "tinkoff", "requests.", "socket", "urllib", "httpx",
        "FORCE_TRADE",
    ]
    for mod_name, mod in modules.items():
        source = inspect.getsource(mod)
        code_tokens = []
        for tok in tokenize.generate_tokens(
                io.StringIO(source).readline):
            if tok.type not in (tokenize.COMMENT,):
                code_tokens.append(tok.string)
        code = "\n".join(code_tokens)
        for pattern in forbidden_patterns:
            assert pattern not in code, (mod_name, pattern)
        # Торговые объекты принятого движка не создаются (единственная
        # принятая зависимость — EngineConfig, конфигурация).
        for name in ("Candle(", "PortfolioLedger(", "EventEngine(",
                     "StrategyRunner(", "BacktestEngine("):
            assert name not in code, (mod_name, name)


def test_profiles_cannot_enable_short():
    """Профиль не может включить SHORT (long-only архитектура,
    Stage F scenarios 17a/17b/17c остаются в силе)."""
    import inspect
    from historical_engine import risk_integration
    source = inspect.getsource(risk_integration)
    wired = re.findall(r"side\s*=\s*TradeSide\.\w+", source)
    assert wired == ["side=TradeSide.LONG"]
    from strategy_risk import (
        SUPPORTED_TRADE_SIDES,
        TradeSide,
    )
    assert SUPPORTED_TRADE_SIDES == (TradeSide.LONG,)
    # И в схеме профилей нет параметра стороны/направления.
    from strategy_profiles.models import ALL_PARAMETER_KEYS
    for key in ALL_PARAMETER_KEYS:
        assert "side" not in key and "direction" not in key \
            and "short" not in key


def test_resolver_uses_only_accepted_engine_config_type():
    """Профильный путь возвращает ТОЧНО принятый тип EngineConfig —
    BacktestEngine/EventEngine принимают его без адаптации (нет
    обёрток, нет новых типов конфигурации)."""
    from historical_engine.models import EngineConfig
    resolved = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    engine = resolved.to_engine_config()
    assert type(engine) is EngineConfig

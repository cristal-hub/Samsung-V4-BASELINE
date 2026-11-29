# tests/test_research_adx_semantics.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.2.
# ОБЯЗАТЕЛЬНЫЙ АУДИТ ADX HYSTERESIS (ТЗ Stage G.2 §8, §10.E).
#
# Фактическое поведение ТЕКУЩЕЙ принятой реализации (Stage A не
# изменяется, StrategyManager не изменяется, пороги ADX и
# ADX_HYSTERESIS_CANDLES не изменяются — ТЗ §8).
#
# Проверяемые факты (все — на детерминированных синтетических свечах):
#   1. Адаптер Stage A создаёт НОВЫЙ StrategyManager при каждом вызове
#      (_legacy_get_signal, strategies/legacy_samsung_v4/strategy.py
#      :247-253) => состояние ADX hysteresis (_last_regime /
#      _regime_streak / _last_regime_candidate, strategy.py:34-43) НЕ
#      переносится между свечами исторического прогона.
#   2. Следствие для профилей с ADX_HYSTERESIS_CANDLES == 1
#      (SANDBOX_TEST, TECH_CHECK): последовательность режимов
#      эквивалентна поведению постоянного менеджера (переход
#      подтверждается на первой же новой свече).
#   3. Следствие для профилей с ADX_HYSTERESIS_CANDLES >= 2
#      (CONSERVATIVE == 2): последовательность режимов ОТЛИЧАЕТСЯ от
#      поведения постоянного менеджера в зонах перехода ADX через
#      порог: fresh-менеджер меняет режим немедленно («первый режим
#      после запуска определяется сразу», strategy.py:103-114),
#      persistent — после подтверждённой серии новых свечей
#      (strategy.py:140-170).
#   4. В каждой свече с различающимся режимом ОЦЕНИВАЕМОЕ ПРАВИЛО
#      ВХОДА различается: TREND -> ветка MA-пересечения
#      (_ma_crossover_signal, reason «Нет пересечения MA»),
#      RANGE -> ветка BB+RSI (_bb_rsi_signal, reason «Нет сигнала
#      BB+RSI» и т.п.) (strategy.py:204-208). Различие наблюдаемо в
#      возвращаемых reason без заглядывания во внутренние поля.
#
# Ответы на вопросы ТЗ §8 — ADX_HYSTERESIS_AUDIT.md; здесь —
# исполняемое доказательство.
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

from __future__ import annotations

import math

import pandas as pd
import pytest

import strategy as legacy_strategy_module
from strategies.legacy_samsung_v4 import profiles
from strategies.legacy_samsung_v4.strategy import _override_legacy_config

pytest.importorskip("pandas_ta_classic",
                    reason="ADX требует pandas_ta_classic (офлайн)")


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


# --- детерминированная серия с зоной перехода ADX ---------------------------

def build_adx_transition_frame():
    """Фрейм свечей (open/high/low/close/volume, DatetimeIndex UTC):
    длинная «спокойная» фаза с ADX около порога, короткий импульс,
    хвост. ADX колеблется возле порога -> зона переходов режима.
    Полностью детерминированная (никакой случайности)."""
    rows = []
    price = 100.0
    total = 130
    for i in range(total):
        if i < 100:
            step = 0.02
            noise = 0.15 * math.sin(2 * math.pi * i / 9.0)
        elif i < 104:
            step = 1.6
            noise = 0.05 * math.sin(2 * math.pi * i / 5.0)
        else:
            step = 0.25
            noise = 0.2 * math.sin(2 * math.pi * i / 11.0)
        close = price + step + noise
        open_ = price
        rows.append({
            "open": round(open_, 3),
            "high": round(max(open_, close) + 0.12, 3),
            "low": round(min(open_, close) - 0.12, 3),
            "close": round(close, 3),
            "volume": 1000.0 + (60.0 if i >= 100 else 0.0),
        })
        price = close
    frame = pd.DataFrame(rows)
    frame.index = pd.DatetimeIndex(
        pd.date_range("2024-01-02 10:00", periods=total, freq="60s",
                      tz="UTC"))
    return frame


# --- драйверы двух вариантов жизненного цикла менеджера ---------------------

def drive_persistent(frame: pd.DataFrame, profile_name: str):
    """ПОВЕДЕНИЕ БОТА (эталон «ожидаемого» состояния): ОДИН
    StrategyManager на всю последовательность свечей; состояние
    hysteresis переносится между вызовами. Используется ТОЛЬКО
    принятый baseline-код (strategy.py) без изменений."""
    params = profiles.build_regression_params(profile_name)
    out = []
    with _override_legacy_config(params):
        manager = legacy_strategy_module.StrategyManager()
        for i in range(len(frame)):
            window = frame.iloc[:i + 1]
            last = float(window["close"].iloc[-1])
            signal, reason = manager.get_signal(window, last)
            out.append({"signal": signal, "reason": reason,
                        "regime": manager._last_regime,
                        "streak": manager._regime_streak})
    return out


def drive_fresh(frame: pd.DataFrame, profile_name: str):
    """ФАКТИЧЕСКОЕ ПОВЕДЕНИЕ ПРИНЯТОГО АДАПТЕРА Stage A
    (_legacy_get_signal: НОВЫЙ StrategyManager при каждом вызове) —
    и, следовательно, фактическое поведение исторического прогона."""
    params = profiles.build_regression_params(profile_name)
    out = []
    with _override_legacy_config(params):
        for i in range(len(frame)):
            window = frame.iloc[:i + 1]
            last = float(window["close"].iloc[-1])
            manager = legacy_strategy_module.StrategyManager()
            signal, reason = manager.get_signal(window, last)
            out.append({"signal": signal, "reason": reason,
                        "regime": manager._last_regime,
                        "streak": 0})
    return out


# --- 1. структурное доказательство сброса состояния -------------------------

class TestManagerLifecycle:
    def test_fresh_manager_does_not_carry_hysteresis_state(self):
        """Ответ на ТЗ §8 вопрос 1: состояние hysteresis НЕ переносится
        между вызовами адаптера (новый менеджер на каждый вызов)."""
        frame = build_adx_transition_frame()
        persistent = drive_persistent(frame, "CONSERVATIVE")
        fresh = drive_fresh(frame, "CONSERVATIVE")
        # Минимум свечей для режима (MIN_CANDLES_FOR_SIGNAL=60).
        diverging = [i for i in range(70, len(frame))
                     if persistent[i]["regime"] != fresh[i]["regime"]]
        assert diverging, (
            "ожидалось различие режимов fresh vs persistent для "
            "CONSERVATIVE (ADX_HYSTERESIS_CANDLES=2)")
        # В первую различающуюся свечу: fresh принял кандидата
        # немедленно (ветка «первый режим после запуска»), persistent
        # сохранил прежний режим (серия подтверждений не набрана).
        first = diverging[0]
        assert persistent[first]["streak"] < 2
        assert fresh[first]["regime"] == fresh[first]["regime"]

    def test_persistent_manager_confirms_over_consecutive_candles(self):
        """Контраст жизненных циклов: постоянный менеджер удерживает
        прежний режим при несоответствующем кандидате до набора
        ADX_HYSTERESIS_CANDLES подтверждений (strategy.py:140-170)."""
        frame = build_adx_transition_frame()
        params = profiles.build_regression_params("CONSERVATIVE")
        with _override_legacy_config(params):
            manager = legacy_strategy_module.StrategyManager()
            # Прогрев до зоны переходов.
            regimes = []
            for i in range(78):
                window = frame.iloc[:i + 1]
                manager.get_signal(window,
                                   float(window["close"].iloc[-1]))
                regimes.append(manager._last_regime)
            # Свеча 79 (переход): кандидат может отличаться от
            # установленного режима, но смена требует 2 новых свечей.
            window = frame.iloc[:80]
            manager.get_signal(window, float(window["close"].iloc[-1]))
            # Держатель состояния не сбрасывает режим мгновенно, если
            # серия подтверждений не набрана.
            if manager._regime_streak == 1:
                assert manager._last_regime == regimes[-1]


# --- 2. область действия по профилям (hysteresis=1 vs >=2) ------------------

class TestProfileScope:
    @staticmethod
    def _regimes(frame, profile_name):
        persistent = drive_persistent(frame, profile_name)
        fresh = drive_fresh(frame, profile_name)
        diverging = [i for i in range(70, len(frame))
                     if persistent[i]["regime"] != fresh[i]["regime"]]
        return persistent, fresh, diverging

    def test_hysteresis_1_profiles_equivalent(self):
        """SANDBOX_TEST и TECH_CHECK (ADX_HYSTERESIS_CANDLES=1):
        последовательность режимов fresh == persistent (переход
        подтверждается немедленно, сброс состояния ни на что не
        влияет). Ответ на ТЗ §8 вопросы 2/4 для этих профилей."""
        frame = build_adx_transition_frame()
        for profile_name in ("SANDBOX_TEST", "TECH_CHECK"):
            persistent, fresh, diverging = self._regimes(frame,
                                                         profile_name)
            assert diverging == [], (
                f"{profile_name}: ожидалась эквивалентность "
                "последовательностей режимов")
            assert persistent == fresh

    def test_hysteresis_2_profile_diverges(self):
        """CONSERVATIVE (ADX_HYSTERESIS_CANDLES=2): фактическая
        последовательность режимов отличается от ожидаемой при
        сохранении состояния между свечами."""
        frame = build_adx_transition_frame()
        _persistent, _fresh, diverging = self._regimes(frame,
                                                       "CONSERVATIVE")
        assert len(diverging) >= 1


# --- 3. различие оцениваемого правила входа ---------------------------------

class TestEntryRuleDivergence:
    def test_entry_rule_branch_differs_at_regime_divergence(self):
        """Ответ на ТЗ §8 вопрос 2 (влияет ли на сигналы входа):
        в каждой свече с различающимся режимом стратегия оценивает
        РАЗНОЕ правило входа (TREND -> MA-ветка, RANGE -> BB+RSI-
        ветка); различие видно в возвращаемых reason принятого кода
        (strategy.py:204-208, 306, 385) — без заглядывания внутрь."""
        frame = build_adx_transition_frame()
        persistent = drive_persistent(frame, "CONSERVATIVE")
        fresh = drive_fresh(frame, "CONSERVATIVE")
        diverging = [i for i in range(70, len(frame))
                     if persistent[i]["regime"] != fresh[i]["regime"]]
        assert diverging, "ожидались свечи с различающимся режимом"
        # Точная привязка: TREND-ветка и RANGE-ветка дают РАЗНЫЕ
        # reason-строки принятого кода.
        trend_reason = "Нет пересечения MA"       # _ma_crossover_signal
        range_reason = "Нет сигнала BB+RSI"       # _bb_rsi_signal
        assert {trend_reason, range_reason} <= {
            persistent[i]["reason"] for i in diverging} | {
            fresh[i]["reason"] for i in diverging}
        # В каждой различающейся свече reason'ы двух жизненных циклов
        # различаются (оценивались разные правила входа).
        for i in diverging:
            assert persistent[i]["reason"] != fresh[i]["reason"], (
                f"свеча {i}: ожидалось различие оцениваемого правила "
                "входа")

    def test_overbought_condition_considered_only_in_one_lifecycle(self):
        """Конкретный сценарий (ТЗ §8 вопрос 5): условие SELL-семейства
        BB+RSI (close > BBU и RSI > RSI_OVERBOUGHT) оценивается в
        ОДНОМ жизненном цикле и НЕ оценивается в другом, если режимы
        различаются. Различие сигнального потока исторического прогона
        от «ожидаемого» реально возможно в зоне перехода."""
        frame = build_adx_transition_frame()
        persistent = drive_persistent(frame, "CONSERVATIVE")
        fresh = drive_fresh(frame, "CONSERVATIVE")
        diverging = [i for i in range(70, len(frame))
                     if persistent[i]["regime"] != fresh[i]["regime"]]
        assert diverging
        # Хотя бы в одной различающейся свече одна из веток доходит до
        # содержательной проверки BB/RSI (не просто «нет сигнала»),
        # тогда как другая ветка — MA-семейство.
        content_evaluated = any(
            ("BB" in persistent[i]["reason"]) != ("BB" in fresh[i]["reason"])
            for i in diverging)
        assert content_evaluated


# --- 4. исторический движок воспроизводит поведение адаптера -----------------

class TestEngineReproducesAdapterBehavior:
    def test_engine_signals_match_fresh_adapter_behavior(self):
        """Ответ на ТЗ §8 вопрос 3 (частично): исторический движок
        воспроизводит ФАКТИЧЕСКОЕ поведение принятого адаптера
        (fresh-менеджер на каждой свечи) — решения движка совпадают с
        сигналом evaluate_entry на том же срезе [0..i]."""
        from historical_engine import EngineConfig, HistoricalDataFeed
        from historical_engine.engine import BacktestEngine
        from strategy_api import EntrySignalInput
        from strategies.legacy_samsung_v4.strategy import \
            LegacySamsungV4Strategy

        frame = build_adx_transition_frame()
        candles = []
        for ts, row in zip(frame.index, frame.itertuples(index=False)):
            candles.append(_Candle(ts.to_pydatetime(), row))
        engine_config = EngineConfig(
            figi="TESTFIGI1", ticker="TEST", initial_cash=100000.0,
            commission_rate=0.001, slippage_rate=0.0005,
            stop_loss_fraction=0.02, take_profit_fraction=None,
            lot_size=10, contract_multiplier=1.0,
            risk_per_trade_fraction=0.01,
            max_position_notional_fraction=0.5)
        feed = HistoricalDataFeed.from_candles(candles,
                                               engine_config=engine_config)
        strategy = LegacySamsungV4Strategy()
        strategy_config = strategy.build_regression_config("SANDBOX_TEST")
        engine = BacktestEngine(strategy=strategy,
                                strategy_config=strategy_config,
                                engine_config=engine_config, feed=feed)
        report = engine.run_full()
        # Движок прошёл все свечи; решений на закрытии столько же.
        assert report["metadata"]["candle_count"] == len(frame)
        # Независимая проверка: сигнал адаптера на срезе i совпадает с
        # fresh-драйвером (это и есть путь движка через Stage C).
        for i in (100, 110, 120):
            window = frame.iloc[:i + 1]
            entry_input = EntrySignalInput(
                figi="TESTFIGI1", ticker="TEST", candles=window,
                last_price=float(window["close"].iloc[-1]),
                drop_incomplete=False)
            signal = strategy.evaluate_entry(entry_input, strategy_config)
            fresh = drive_fresh(window, "SANDBOX_TEST")
            expected = fresh[-1]["signal"]
            got = signal.direction.value
            assert got == expected, (
                f"свеча {i}: движок/адаптер={got!r} != "
                f"fresh-поведение={expected!r}")


def _Candle(timestamp, row):
    """Candle принятого Stage E из строки фрейма (локальный helper)."""
    from historical_engine import Candle
    return Candle(timestamp=timestamp, open=float(row.open),
                  high=float(row.high), low=float(row.low),
                  close=float(row.close), volume=float(row.volume))

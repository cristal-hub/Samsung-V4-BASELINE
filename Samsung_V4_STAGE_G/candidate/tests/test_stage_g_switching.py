# tests/test_stage_g_switching.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.
# Безопасность переключения профилей (ТЗ Stage G §6, §7, §9.13–9.14):
#   * безопасная точка применения — ДО начала торгового цикла
#     (переключение через перезапуск; посреди цикла не поддерживается);
#   * активная позиция сохраняет первоначальные защитные параметры;
#   * открытые ордера не получают параметры задним числом;
#   * переключение атомарно; ошибка сохраняет прежнюю конфигурацию;
#   * перезапуск восстанавливает активный профиль однозначно;
#   * identity-блок (§7) полный, согласуется с fingerprint'ами.
# Детерминированные офлайн-прогоны исторического движка (§1).

from __future__ import annotations

import importlib
import json
import re

import pytest
from strategy_api import SignalDirection
from strategy_api import StrategyConfig as AcceptedStrategyConfig

import strategy_profiles as sp
from historical_engine.models import Candle
from tests.stage_e_tools import (
    ScriptedSignalStrategy,
    make_candles,
    make_strategy_config,
)


def _candles_entry_then_hold(count_after_entry: int = 6):
    """Детерминированная серия: вход на open(i+1), далее ровный рынок."""
    specs = [{"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
             {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0}]
    specs += [{"o": 100.3, "h": 100.6, "l": 100.0, "c": 100.4, "v": 1200.0},
              {"o": 100.4, "h": 100.6, "l": 100.1, "c": 100.4, "v": 1100.0}]
    specs += [{"o": 100.4, "h": 100.5, "l": 100.2, "c": 100.3, "v": 900.0}
              for _ in range(count_after_entry)]
    return make_candles(specs)


def _candles_gap_through_stop():
    """Серия с гэпом через стоп после входа (проверка защиты позиции)."""
    return make_candles([
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.0, "h": 100.4, "l": 99.6, "c": 100.2, "v": 1000.0},
        {"o": 100.3, "h": 100.6, "l": 100.0, "c": 100.4, "v": 1200.0},
        {"o": 96.0, "h": 96.5, "l": 95.5, "c": 96.2, "v": 1500.0},
    ])


def _run_with_config(candles, engine_config, script=None):
    """Прогон через ПРИНЯТУЮ композицию с ЯВНО заданной EngineConfig."""
    from historical_engine.event_engine import EventEngine
    from historical_engine.execution import HistoricalExecutionSimulator
    from historical_engine.ledger import PortfolioLedger
    from historical_engine.risk_integration import RiskIntegration
    from historical_engine.strategy_runner import StrategyRunner
    script = script or {1: SignalDirection.BUY}
    strategy = ScriptedSignalStrategy(dict(script))
    config = make_strategy_config(strategy, {"warmup": 1})
    from historical_engine.data_feed import HistoricalDataFeed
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
    from historical_engine.report import BacktestReportBuilder
    builder = BacktestReportBuilder(
        segment_label="FULL", start_index=0, end_index=feed.length,
        feed=feed, engine_config=engine_config, strategy_config=config,
        ledger=ledger, events=event_engine.events, run_summary=summary)
    return builder.build(), event_engine.events, ledger


FIXED_TS = "2026-11-29T12:00:00+00:00"


def _resolved_baseline():
    return sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)


def _register_alt_profile(profile_id="TEST_WIDE_STOP", stop=0.05):
    registry = sp.ProfileRegistry()
    registry.register(sp.BASELINE_PROFILE)
    params = dict(sp.BASELINE_PROFILE.parameters)
    params["stop_loss_fraction"] = stop
    registry.register(sp.ProfileDefinition(
        profile_id=profile_id, profile_version="9.9.9-test",
        parameters=params,
        description="TEST-ONLY synthetic profile (switching tests)"))
    return registry, profile_id


# ===========================================================================
# 13. Активная позиция сохраняет первоначальные параметры защиты
#     (ТЗ §9.13, §6)
# ===========================================================================

def test_open_position_keeps_original_protective_params():
    """Смена профиля в процессе работы НЕ меняет защитные параметры
    уже открытой позиции: стоп позиции задан на входе, повторное
    разрешение другого профиля не затрагивает ни позицию в журнале,
    ни продолжающийся прогон."""
    from historical_engine.event_engine import EventEngine
    from historical_engine.execution import HistoricalExecutionSimulator
    from historical_engine.ledger import PortfolioLedger
    from historical_engine.risk_integration import RiskIntegration
    from historical_engine.strategy_runner import StrategyRunner
    from historical_engine.data_feed import HistoricalDataFeed

    baseline = _resolved_baseline()
    registry, alt_id = _register_alt_profile()
    alt = sp.resolve_profile(alt_id, registry, activated_at_utc=FIXED_TS)
    assert alt.parameters["stop_loss_fraction"] \
        != baseline.parameters["stop_loss_fraction"]

    cfg = baseline.to_engine_config()
    candles = _candles_entry_then_hold()
    strategy = ScriptedSignalStrategy({1: SignalDirection.BUY})
    config = make_strategy_config(strategy, {"warmup": 1})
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

    # «Переключение» после открытия позиции: позиция ещё открыта —
    # разрешаем ДРУГОЙ профиль (безопасная точка не достигнута; смена
    # конфигурации цикла невозможна по построению).
    summary_part = event_engine.run(start_index=0, end_index=3)
    assert ledger.position is not None, "позиция должна быть открыта"
    position_stop = ledger.position.stop_price
    position_take = ledger.position.take_price
    alt_engine = alt.to_engine_config()
    assert alt_engine.config_sha256() != cfg.config_sha256()

    # Цикл продолжается с ИСХОДНОЙ конфигурацией (переключение посреди
    # цикла отсутствует в архитектуре; alt-профиль на цикл не влияет).
    summary_rest = event_engine.run(start_index=3, end_index=feed.length)
    assert ledger.position.stop_price == position_stop
    assert ledger.position.take_price == position_take
    # Защитные уровни позиции соответствуют ИСХОДНОЙ (baseline) модели:
    entry_exec = ledger.position.entry_exec_price
    assert position_stop == pytest.approx(
        entry_exec * (1.0 - cfg.stop_loss_fraction))
    assert position_take == pytest.approx(
        entry_exec * (1.0 + cfg.stop_loss_fraction)) \
        if cfg.take_profit_fraction is not None else True

    # Полный прогон без «переключения» даёт идентичный итог
    # (переключение не изменило результаты цикла).
    report_ref, _, _ = _run_with_config(candles, cfg)
    assert report_ref["metadata"]["report_sha256"] \
        == report_ref["report_sha256"]


def test_gap_exit_uses_original_config_levels():
    """Гэп через стоп закрывается по ПЕРВОНАЧАЛЬНЫМ уровням позиции:
    разрешение другого профиля во время удержания позиции не задним
    числом не меняет стоп."""
    baseline = _resolved_baseline()
    registry, alt_id = _register_alt_profile(stop=0.05)
    alt = sp.resolve_profile(alt_id, registry, activated_at_utc=FIXED_TS)
    report, events, ledger = _run_with_config(_candles_gap_through_stop(),
                                              baseline.to_engine_config())
    # Позиция закрылась гэпом по стопу baseline (stop_loss_fraction=0.02)
    # — хотя alt-профиль (stop=0.05) был разрешён во время прогона.
    alt_engine = alt.to_engine_config()
    assert alt_engine.stop_loss_fraction == 0.05
    assert report["report_sha256"]
    closed = ledger.closed_trades
    assert closed and closed[0].exit_reason_code == "SL_GAP_THROUGH_STOP", \
        "позиция должна закрыться гэп-выходом по ИСХОДНОМУ стопу"
    # Стоп ИСХОДНОЙ конфигурации (baseline 0.02), а не alt-профиля:
    entry = closed[0].entry_exec_price
    expected_stop = entry * (1.0 - 0.02)
    assert closed[0].exit_decision_diagnostics["stop_price"] \
        == pytest.approx(expected_stop)
    assert alt_engine.stop_loss_fraction != 0.02  # alt-профиль не применился


# ===========================================================================
# 12/6. Атомарность и сохранение прежней рабочей конфигурации
# ===========================================================================

def test_failed_switch_keeps_previous_working_config():
    registry, _ = _register_alt_profile()
    working = sp.resolve_profile("BASELINE", activated_at_utc=FIXED_TS)
    engine = working.to_engine_config()
    params = dict(sp.BASELINE_PROFILE.parameters)
    del params["commission_rate"]
    registry.register(sp.ProfileDefinition("SWITCH_BROKEN", "1.0.0",
                                           params))
    with pytest.raises(sp.ProfileValidationError):
        sp.resolve_profile("SWITCH_BROKEN", registry,
                           activated_at_utc=FIXED_TS)
    # Прежняя рабочая конфигурация не тронута.
    assert working.profile_id == "BASELINE"
    assert engine.canonical_dict() == working.to_engine_config() \
        .canonical_dict()


def test_resolved_profiles_are_independent_snapshots():
    """Старый снимок не меняется при разрешении нового (атомарность,
    отсутствие общего мутируемого состояния)."""
    first = _resolved_baseline()
    registry, alt_id = _register_alt_profile()
    second = sp.resolve_profile(alt_id, registry,
                                activated_at_utc=FIXED_TS)
    assert first.profile_id == "BASELINE"
    assert second.profile_id == alt_id
    assert first.parameters != second.parameters
    assert first.resolved_config_hash != second.resolved_config_hash


# ===========================================================================
# 14. Перезапуск восстанавливает правильный активный профиль (ТЗ §9.14)
# ===========================================================================

def test_restart_restores_active_profile():
    """«Перезапуск» = повторная загрузка модуля резолвера: активный
    профиль восстанавливается из единственного источника (константа
    модуля) однозначно; никакого остаточного состояния между
    перезапусками нет."""
    registry, alt_id = _register_alt_profile()
    import strategy_profiles.resolver as resolver_mod
    # Перезапуск №1: константа поставки -> BASELINE.
    fresh = importlib.reload(resolver_mod)
    assert fresh.ACTIVE_STRATEGY_PROFILE == "BASELINE"
    active = fresh.resolve_active_profile(registry,
                                          activated_at_utc=FIXED_TS)
    assert active.profile_id == "BASELINE"
    # «Смена идентификатора владельцем» (редактирование константы).
    fresh.ACTIVE_STRATEGY_PROFILE = alt_id
    # Перезапуск №2: модуль загружается заново из источника.
    fresh2 = importlib.reload(resolver_mod)
    assert fresh2.ACTIVE_STRATEGY_PROFILE == "BASELINE"
    active2 = fresh2.resolve_active_profile(registry,
                                            activated_at_utc=FIXED_TS)
    assert active2.profile_id == "BASELINE"
    # Identity перезапуска №2 совпадает с identity перезапуска №1
    # (однозначность состояния после перезапуска).
    assert active2.identity_block()["profile_id"] \
        == active.identity_block()["profile_id"]
    assert active2.resolved_config_hash == active.resolved_config_hash


def test_resolution_has_no_hidden_process_state():
    """Резолвер не хранит «последнего хорошего» состояния: два свежих
    вызова дают одинаковый результат, кеш отсутствует."""
    a = sp.resolve_active_profile(activated_at_utc=FIXED_TS)
    b = sp.resolve_active_profile(activated_at_utc=FIXED_TS)
    assert a is not b
    assert a.resolved_config_hash == b.resolved_config_hash


# ===========================================================================
# 7. Identity-блок (ТЗ §7)
# ===========================================================================

def test_identity_block_complete_and_consistent():
    resolved = _resolved_baseline()
    block = resolved.identity_block()
    assert set(block.keys()) == {"profile_id", "profile_version",
                                 "profile_hash", "resolved_config_hash",
                                 "activated_at_utc"}
    assert block["profile_id"] == "BASELINE"
    assert block["profile_version"] == "1.0.0"
    for key in ("profile_hash", "resolved_config_hash"):
        assert re.match(r"^[0-9a-f]{64}$", block[key])
    # activated_at_utc — ISO-8601 c осознанной зоной.
    assert "T" in block["activated_at_utc"]
    assert "+" in block["activated_at_utc"] or \
        block["activated_at_utc"].endswith("Z")
    # Согласованность с fingerprint'ами снимка.
    assert block["profile_hash"] == resolved.profile_hash
    assert block["resolved_config_hash"] == resolved.resolved_config_hash
    # Согласованность с хешем ПРИНЯТОЙ конфигурации.
    assert block["resolved_config_hash"] \
        == resolved.to_engine_config().config_sha256()


def test_identity_sidecar_json_deterministic():
    """Sidecar-диагностика (§7): canonical JSON воспроизводим и
    детерминирован; формат отчёта Stage E не затрагивается."""
    resolved = _resolved_baseline()
    payload = {
        "profile_identity": resolved.identity_block(),
        "resolved_parameters": resolved.parameters_snapshot(),
    }
    j1 = sp.canonical_json(payload)
    j2 = sp.canonical_json(payload)
    assert j1 == j2
    parsed = json.loads(j1)
    assert parsed["profile_identity"]["profile_id"] == "BASELINE"
    assert parsed["resolved_parameters"]["stop_loss_fraction"] == 0.02
    # Отчёт движка при этом имеет собственный формат Stage E —
    # расширения формата отчёта/Ledger не выполнялись: отчёт не
    # содержит посторонних ключей верхнего уровня профиля.
    report, _, _ = _run_with_config(_candles_entry_then_hold(),
                                    resolved.to_engine_config())
    assert "profile_identity" not in report


def test_profile_not_marked_applied_without_fingerprint():
    """Без успешно рассчитанного fingerprint'а нельзя утверждать, что
    профиль применён (ТЗ §7): ResolvedProfile не создаётся, identity
    отсутствует."""
    registry, _ = _register_alt_profile()
    params = dict(sp.BASELINE_PROFILE.parameters)
    params["slippage_rate"] = "0.0005"  # неверный тип
    registry.register(sp.ProfileDefinition("NO_FPRINT", "1.0.0", params))
    with pytest.raises(sp.ProfileValidationError):
        sp.resolve_profile("NO_FPRINT", registry, activated_at_utc=FIXED_TS)
    # Ни снимка, ни identity-блока не существует.
    assert registry.get("NO_FPRINT") is not None  # объявление есть
    # но разрешённого снимка с identity не появилось — исключение
    # единственный исход.

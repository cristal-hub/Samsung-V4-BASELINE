# SAMSUNG V4 — STAGE G.1 — STAGE G → STAGE E CONFIGURATION FLOW

Фактическая схема передачи конфигурации (ТЗ G.1 §7), построенная по
коду, а не по документации. Для каждого перехода: существует ли
реально, какой объект передаётся, какие параметры передаются/теряются,
кто остаётся вне профиля. READ-ONLY; ссылки — код `bfe8f54…`.

## 0. Главная находка

Механизм Stage G — ПРИНЯТАЯ, валидированная и паритет-доказанная
инфраструктура, которая в принятом состоянии имеет **ноль production-вызовов**:

```
$ grep -rn "strategy_profiles" --include="*.py" <candidate>
  → только tests/test_stage_g_*.py (3 файла)
$ grep -rn "resolve_active_profile|to_engine_config|resolve_profile" \
        historical_engine/ strategy_*.py main.py ...
  → (пусто)
```

Цепочка «Strategy Profile → … → Report» существует как API и как
проверенная возможность (46 тестов Stage G), но ни один принятый модуль
движка/бота её не вызывает. Это и есть центральный интеграционный
пробел (G1 в INTEGRATION_GAP_ANALYSIS.md).

## 1. Схема по переходам

```
[П1] Strategy Profile → Profile Resolver
[П2] Profile Resolver → ResolvedProfile
[П3] ResolvedProfile → EngineConfig          ← РАЗРЫВ (нет production-вызова)
[П4] EngineConfig → EventEngine
[П5] EngineConfig → StrategyRunner → Entry   ← вход получает ТОЛЬКО figi/ticker
[П6] EngineConfig → RiskIntegration → Stage D
[П7] Stage D → Execution (SizingResult)
[П8] EngineConfig → Execution (цены/издержки/уровни)
[П9] Execution/Ledger → Report               ← identity профиля НЕ доходит
[П10] Стратегический выход ← обратный вызов Entry-сигнала
```

### П1. Strategy Profile → Profile Resolver — СУЩЕСТВУЕТ

* Где: strategy_profiles/resolver.py:60–140 (`resolve_profile`), :166–178
  (`resolve_active_profile` — читает константу ACTIVE_STRATEGY_PROFILE, :57).
* Объект: `profile_id: str` → `ProfileDefinition` из реестра
  (registry.py:75–107; DEFAULT_REGISTRY содержит ровно один BASELINE, :105–107).
* Параметры: не передаются — объявление самодостаточно; поиск по id,
  fail-closed: неизвестный id → UnknownProfileError БЕЗ fallback (:88–94).
* Потери: нет. Вне профиля: любой ключ вне ALL_PARAMETER_KEYS (13) —
  rejected (validation.py:77–81).

### П2. Profile Resolver → ResolvedProfile — СУЩЕСТВУЕТ (атомарно)

* Где: resolver.py:101–140 — полнота/типы/значения (validation.py:59–147),
  совместимость решает ПРИНЯТЫЙ конструктор EngineConfig
  (_build_engine_config_checked :143–163), инвариант fingerprint:
  `resolved_config_hash == EngineConfig.config_sha256()` (:123–127).
* Объект: ResolvedProfile (frozen; models.py:168–266) — 13 параметров +
  identity-блок {profile_id, profile_version, profile_hash,
  resolved_config_hash, activated_at_utc} (models.py:247–261).
* Потери: нет (атомарность: без полного успеха снимок не создаётся;
  тесты test_no_partial_application_on_resolution_error,
  test_no_hidden_fallback_when_active_profile_corrupt).
* Вне профиля: calendar (models.py EngineConfig:417) — фиксирован None
  (resolver.py:162), схемой v1 не задаётся.

### П3. ResolvedProfile → EngineConfig — API СУЩЕСТВУЕТ, ПРОДАКШН-ВЫЗОВА НЕТ

* Где: ResolvedProfile.to_engine_config() (models.py:217–245) — строит
  EngineConfig ТОЛЬКО через принятый конструктор (все проверки Stage E
  наследуются), calendar=None.
* Параметры: все 13 (полный перенос, без потерь).
* Статус интеграции: **вызывается ТОЛЬКО тестами Stage G** (grep:
  callers вне tests — пусто). Принятый конвейер Stage E получает
  EngineConfig аргументом извне (tests/stage_e_tools.py::make_engine_config
  в тестах Stage E/F). Т.е. механизм готов, «последний километр» —
  точка сборки прогона — не реализован (осознанно: Stage G не имел
  мандата менять вызовы принятых тестов/движка).

### П4. EngineConfig → EventEngine — СУЩЕСТВУЕТ

* Где: BacktestEngine._build_components (engine.py:169–177) передаёт
  engine_config в EventEngine; EventEngine хранит его
  (event_engine.py:47–63) и использует компоненты, построенные от
  конфигурации (simulator/runner).
* Параметры: объект целиком (14 полей). Фазы цикла детерминированы
  (event_engine.py:1–24 docstring; run :210–276).
* Потери: нет (EventEngine сам параметров не расходует — расходуют
  simulator/runner, ниже).

### П5. EngineConfig → StrategyRunner → Entry — СУЩЕСТВУЕТ, НО ВХОД ПОЛУЧАЕТ ТОЛЬКО figi/ticker

* Где: StrategyRunner.evaluate_entry_signal (strategy_runner.py:223–244):
  `EntrySignalInput(figi=self._engine_config.figi, ticker=
  self._engine_config.ticker, candles=срез[0..i], last_price=close(i),
  drop_incomplete=False)`.
* Параметры входа: **НЕ из EngineConfig и НЕ из профиля** — из
  StrategyConfig.params (self._strategy_config, :242), который движку
  передаётся ОТДЕЛЬНЫМ аргументом (engine.py:112–113,160–166).
* Теряется для профиля: ВСЕ 14 входных параметров (MA/BB/RSI/ADX/объём).
  Их единственный принятый источник — build_regression_config
  (strategies/legacy_samsung_v4/strategy.py:132–160, origin=
  'regression_harness' — fail-closed :162–174,186–194).
* Ответ на вопрос ТЗ G.1 §3.7: Entry-логика НЕ получает параметры
  профиля Stage G — она использует собственные значения из Stage A
  модулей через адаптер. ПРОВЕРЕНО кодом.

### П6. EngineConfig → RiskIntegration → Stage D — СУЩЕСТВУЕТ

* Где: RiskIntegration.__init__ (risk_integration.py:55–73): RiskPolicy
  строится из EngineConfig.risk_per_trade_fraction /
  max_position_notional_fraction + (strategy_id, config_hash) от
  StrategyConfig.
* Параметры передаются: risk_per_trade_fraction, max_position_notional_fraction,
  lot_size, contract_multiplier, figi, commission_rate (per-unit cost,
  :125–126), stop_loss_fraction (стоп для геометрии, :123), cash
  (фактический, :132).
* Теряется: live-only риск-правила (дневные лимиты, портфельная
  экспозиция) — их в Stage D просто нет (F-матрица NOT SUPPORTED).
* Вне профиля: идентичность политики (strategy_id/config_hash) —
  от StrategyConfig, не от профиля; policy_hash меняется при смене
  профиля КОСВЕННО (доли входят в hash, strategy_risk.py:479,619–622).

### П7. Stage D → Execution — СУЩЕСТВУЕТ

* Где: HistoricalExecutionSimulator.execute_pending_entry
  (execution.py:264–326): sizing = risk.size_entry(...) → только
  SIZED даёт объём (:283–296); quantity кратно lot_size.
* Параметры: SizingResult.quantity (единственный источник объёма).
* Потери: нет — блокирующие исходы переносятся в журнал с reason_code
  Stage D (:286–296).

### П8. EngineConfig → Execution — СУЩЕСТВУЕТ

* Где: execution_buy_price/execution_sell_price (execution.py:248–260 —
  slippage_rate); entry_commission (:301 — commission_rate);
  stop_price/take_price (:327–329 — stop/take fractions, фиксируются в
  позиции на входе); contract_multiplier (:299–310); гэп-выход и
  внутрисвечная защита — теми же уровнями.
* Параметры передаются: slippage_rate, commission_rate,
  stop_loss_fraction, take_profit_fraction, contract_multiplier, figi.
* Потери: нет (все 6 профильных execution/exit-параметров доходят).
* Вне профиля: модельные механики (next-open, adverse-only, SL-first,
  без частичных исполнений) — не параметры, константы принятой модели.

### П9. Execution/Ledger → Report — СУЩЕСТВУЕТ, identity профиля НЕ доходит

* Где: BacktestReportBuilder (report.py:155–184). metadata содержит:
  data_sha256, engine_config_sha256, strategy_id, strategy_version,
  strategy_config_hash, risk_policy_hash, calendar_sha256, run_id
  (:168–184); execution_model (:189–212) и risk_integration (:213–222)
  публикуют фактические параметры издержек/риск-долей.
* Связь с профилем: КОСВЕННАЯ — engine_config_sha256 ==
  ResolvedProfile.resolved_config_hash (инвариант resolver.py:123–127,
  тест test_resolved_config_hash_equals_engine_config_sha).
* Теряется: profile_id/profile_version/profile_hash/activated_at_utc —
  в отчёте НЕ публикуются. Stage G заложил sidecar-JSON
  (identity_block, models.py:247–261; PROFILE_SWITCHING_DESIGN.md §5;
  тест test_identity_sidecar_json_deterministic), но сшивку sidecar с
  прогоном в принятом коде никто не выполняет (нет caller'а).
* Ledger: позиции/трейды несут risk_policy_hash (ledger.py:48,79,280,358)
  — производный от Stage D, profile-полей нет.

### П10. Стратегический выход ← Entry-сигнал — СУЩЕСТВУЕТ (обратная зависимость)

* SignalExitEvaluator (strategy_runner.py:53–103) вызывает ТОТ ЖЕ
  evaluate_entry, что и вход: SELL → STRATEGIC_EXIT.
* Следствие для профилей: изменение ВХОДНЫХ параметров (Stage A-контур)
  меняет и поведение стратегического выхода; Stage G-профиль на
  стратегический выход НЕ влияет (только на защитные уровни).
  При единых исследованиях вход и стратегический выход всегда
  согласованы (один вызов), рассинхрон невозможен.

## 2. Сводная таблица переходов

| Переход | Существует? | Объект | Передаётся | Теряется/вне профиля |
|---|---|---|---|---|
| Profile → Resolver | ДА | profile_id → ProfileDefinition | id (fail-closed lookup) | — |
| Resolver → ResolvedProfile | ДА (атомарно) | ResolvedProfile | 13 параметров + identity | calendar (вне схемы v1) |
| ResolvedProfile → EngineConfig | API ДА; **caller ТОЛЬКО тесты** | EngineConfig (13 полей + calendar=None) | 13/13 | нет потерь; нет production wiring |
| EngineConfig → EventEngine | ДА | объект | целиком | — |
| EngineConfig → Entry | ДА, но **только figi/ticker** | EntrySignalInput | figi, ticker, candles, last_price | **14 входных параметров** — приходят из StrategyConfig (Stage A), вне профиля |
| EngineConfig → Risk (Stage D) | ДА | RiskPolicy + SizingInput | risk/cap доли, lot, multiplier, figi, commission per-unit, stop | live-only лимиты (нет потребителя); identity политики — от StrategyConfig |
| Stage D → Execution | ДА | SizingResult | quantity | — |
| EngineConfig → Execution | ДА | — | slippage, commission, stop/tp доли, multiplier | модельные механики (не параметры) |
| Ledger → Report | ДА | metadata | engine_config_sha256, strategy_config_hash, risk_policy_hash, run_id, data_sha256 | **profile_id/profile_hash/activated_at_utc не публикуются** (sidecar существует, сшивки нет) |
| Entry-сигнал → стратегический выход | ДА | Signal | тот же вызов | — |

## 3. Ответы на контрольные вопросы ТЗ G.1 §7

1. Схема Strategy Profile → … → Report: элементы СУЩЕСТВУЮТ как принятые
   API, но цепочка НЕ смонтирована: единственный разрыв — между
   ResolvedProfile и точкой сборки прогона (П3) и между sidecar-identity
   и отчётом (П9).
2. Что теряется на переходах: на самих переходах потери параметров НЕТ
   (13/13 доходят до EngineConfig и расходуются полностью). Теряется
   ДРУГОЕ: (а) входные параметры вообще не проходят через профиль;
   (б) identity профиля не доходит до отчёта.
3. Entry получает параметры профиля? НЕТ — только figi/ticker из
   EngineConfig; пороги/периоды — из StrategyConfig.params через
   Stage A адаптер (проверено strategy_runner.py:233–244 + adapter).
4. Вне профиля остаются: 14 входных параметров, calendar, live-зона
   config.py, identity/производные значения, модельные механики.

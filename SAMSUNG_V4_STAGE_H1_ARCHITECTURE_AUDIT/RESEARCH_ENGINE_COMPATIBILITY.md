# SAMSUNG V4 — STAGE H.1 — RESEARCH ENGINE COMPATIBILITY

Совместимость Stage E/E.1 и Stage G.2 с пользовательскими стратегиями:
что уже возможно, что блокирует, какой интерфейс нужен. READ-ONLY аудит.

## 1. Факт уровня типов: движок уже принимает ЛЮБУЮ стратегию Stage A

`BacktestEngine.__init__(*, strategy: Strategy, strategy_config:
StrategyConfig, engine_config: EngineConfig, feed: HistoricalDataFeed)`
(historical_engine/engine.py:110-138). Проверки конструктора:

1. `isinstance(strategy, Strategy)` — контракт Stage A (engine.py:115-117);
2. точный тип StrategyConfig / EngineConfig / HistoricalDataFeed
   (engine.py:118-126);
3. `strategy_config.strategy_id == strategy.strategy_id` (engine.py:127-131);
4. совместимость конфигураций фида и движка — интервал свечей, gap_policy,
   календарь (validate_feed_engine_config_consistency, engine.py:45-104).

НИКАКОЙ проверки, что стратегия — именно legacy: движок не знает о
legacy-адаптере ничего. `StrategyRunner` аналогично требует
`isinstance(strategy, Strategy)` (strategy_runner.py:174-177).
**Вывод: на уровне движка привязки к legacy-стратегии НЕ существует.**

## 2. Где фактически стоит привязка к legacy: слой G.2

Единственная точка жёсткой привязки — Research Run Adapter Stage G.2:

| Привязка | Место | Содержание |
|---|---|---|
| поле spec | research/run_spec.py:90 (`legacy_entry_profile`) | spec требует ИМЯ исторического профиля Stage A (SANDBOX_TEST/TECH_CHECK/CONSERVATIVE — run_spec.py:73-76) |
| создание стратегии | research/run_adapter.py:273-275 (`strategy = LegacySamsungV4Strategy()`; `strategy_config = strategy.build_regression_config(spec.legacy_entry_profile)`) | адаптер физически не может запустить другую стратегию: класс зашит |
| hardcode профиля Stage G | run_spec.py:112 (`engine_profile_id` → resolve_profile) | это корректная привязка к SIM-контуру (не legacy-специфична) |

Следствия:

* сегодня можно исследовать только legacy-стратегию, и только с тремя
  принятыми наборами входных параметров (значения ограничены
  profiles.py::PROFILES — новые значения = новая стратегия, ТЗ G.1 §12);
* пользовательская стратегия (любая реализация Stage A) НЕ проходит через
  адаптер G.2 — но ПРЯМОЙ путь в движок для неё уже открыт:
  `BacktestEngine(strategy=my_strategy, strategy_config=my_config,
  engine_config=…, feed=…).run_full()` полностью легален принятым API.

## 3. Что обязана реализовать пользовательская стратегия для движка

Полный контракт — STRATEGY_RUNTIME_CONTRACT.md (§1-§8). Кратко,
с указанием принятых точек контроля:

| Требование | Контроль в принятом коде |
|---|---|
| Наследование `strategy_api.Strategy` | engine.py:115-117 (isinstance) |
| Совпадение strategy_id конфигурации и стратегии | engine.py:127-131; strategy_runner.py:187-191 |
| param_specs/validate/normalize (типизированные параметры, без умолчаний) | strategy_api.py:960-988 |
| StrategyConfig с корректным config_hash (формат 64 hex) | strategy_api.py:564-581 (validate_config_hash_format) |
| evaluate_entry(EntrySignalInput, StrategyConfig) → Signal | strategy_api.py:1021-1029 |
| Состояние — только Stage B менеджер | strategy_runner.py:199-204; StateConfigMismatchError — strategy_state.py:129 |
| Детерминированность (нет времени/сети/рандома) | гарантии движка event_engine.py:20-24; требование к стратегии — Stage A контракт |
| Атрибутация каждого решения (strategy_id, config_hash, FIGI) | strategy_contracts.py:344-382 |

Существующий «дорожный» пример реализации контракта — legacy-адаптер
(strategies/legacy_samsung_v4/strategy.py) — он же документирует
специфичное ограничение origin='regression_harness', которое НЕ является
общим требованием контракта (это осознанная изоляция legacy;
`Strategy.get_config` по умолчанию допускает origin='engine' —
strategy_api.py:992-997).

## 4. Как движок передаёт данные и принимает решение (проверенная цепочка)

1. Фаза 3 на свече i: `runner.begin_candle(i)` → `entry_decision()`
   (event_engine.py:152-206);
2. `evaluate_entry_signal()`: срез `feed.entry_dataframe_upto(i)`
   [0..i], last_price=close(i), drop_incomplete=False
   (strategy_runner.py:223-244);
3. `EntryEvaluationRunner.evaluate` → EntryEvaluation
   (strategy_contracts.py:761-901);
4. решение на закрытии → отложенное исполнение на open(i+1)
   (event_engine.py:97-134); при открытой позиции — exit-контур:
   price gate (`check_price`, PRICE_MAX_AGE_SECONDS=None) →
   стратегический оценщик (SELL-маппинг SignalExitEvaluator) +
   защитный оценщик (SL/TP уровней) → Stage C merge
   (strategy_runner.py:274-294);
5. отчёт: report.py:155-184 — metadata с engine_version, segment_label,
   start/end_index, candle_count, first/last_candle_timestamp, figi,
   ticker, data_sha256, engine_config_sha256, strategy_id,
   strategy_version, strategy_config_hash, risk_policy_hash,
   calendar_sha256, run_id.

## 5. Как передать параметры пользовательской стратегии (проект)

Сегодняшний единственный принятый путь подачи параметров в движок —
StrategyConfig, построенный стратегией. Для legacy путь закрытый
(build_regression_config); для пользовательских стратегий предлагается
общий контрактный путь (без изменения принятых файлов):

```
params_profile.json (USER_STRATEGY_SWITCHING_DESIGN.md §2)
   │  валидация: validate_params + normalize_params (контракт стратегии)
   ▼
strategy.get_config(normalized_params, origin="research_harness")
   → StrategyConfig (config_hash вычислен контрактом Stage A.2)
   │
   ▼
BacktestEngine(strategy, strategy_config, engine_config, feed)  [принят]
```

Примечания:

* `get_config` с произвольным origin — общий контракт Stage A
  (strategy_api.py:992-1017); legacy-адаптер ограничивает origin своим
  контрактом, но общий ABC — нет. Значение origin='research_harness'
  — НОВОЕ имя метаданных (не торговое 'engine', не legacy
  'regression_harness'); вопрос согласования — B2 в
  BLOCKERS_AND_OPEN_QUESTIONS.md;
* параметры НЕ передаются в движок напрямую — движок их не знает:
  он видит только StrategyConfig; это сохраняет границу
  «параметры ≠ инфраструктура»;
* RiskPolicy Stage D строится от (strategy_id, config_hash) — риск
  автоматически привязывается к пользовательской конфигурации
  (risk_integration.py:55-73), отдельной настройки не требуется.

## 6. Обобщение Research Run Adapter (проект v2; G.2 не изменяется)

Требование ТЗ §4D: «исторический движок должен быть способен
исследовать разные пользовательские стратегии, а не только воспроизводить
одну старую реализацию». Изменение принятых файлов G.2 запрещено (ТЗ
H.1 §6), поэтому обобщение — НОВЫЙ слой (предложение):

```
research2/ (НОВЫЕ файлы; имя — пример, вопрос именования — B1)
  run_spec_v2.py    ResearchRunSpecV2:
                      schema_version='research_run_spec_v2'
                      strategy_id            (из реестра Stage A)
                      strategy_version       (проверка совпадения)
                      params_profile_ref     (имя профиля + content_sha256,
                                              или inline params)
                      engine_profile_id      (Stage G, как в v1)
                      figi/ticker/initial_cash/lot_size/
                        contract_multiplier  (сверка с SIM-профилем, как v1)
                      calendar_mode(+sha) / data_source_id /
                        data_sha256_expected (как v1)
  run_adapter_v2.py run_research_v2(spec, feed, *, sidecar_dir, registry=None):
                      1) spec.validate()
                      2) resolve SIM-профиля (Stage G API)
                      3) EngineConfig = to_engine_config()
                      4) стратегия из реестра Stage A (get_strategy)
                         + config через get_config (origin research_harness)
                      5) проверки совместимости (spec↔профили↔фид —
                         принятые функции G.2/Stage E.1)
                      6) BacktestEngine(...)                [принят]
                      7) run_full() / run_segments()        [принят]
                      8) sidecar v2 (+definition hash)      [конвенции G.2]
                      9) ResearchRunResultV2
```

Свойства: та же fail-closed последовательность; ноль изменений Stage
A–G.2; паритет-тест «v2-адаптер на legacy == v1-адаптер» обязателен
(регрессионный мост между контурами).

## 7. Что уже обеспечивает G.2 и переиспользуется без изменений

| Механизм G.2 | Место | Пригодность для v2 |
|---|---|---|
| Сверка spec ↔ разрешённый профиль | run_adapter.py:150-183 | переиспользуется полностью |
| Календарный режим ABSENT/PRESENT + сверка отпечатка | run_adapter.py:290-314 | переиспользуется |
| Обязательный data_sha256 (без фиктивных значений) | run_adapter.py:134-147 | переиспользуется |
| validate_feed_engine_config_consistency | engine.py:45-104 (принят Stage E.1) | переиспользуется |
| Инвариант resolved_config_hash == config_sha256 | run_adapter.py:338-341 | переиспользуется |
| identity core / run_id / sidecar запись | identity_sidecar.py | переиспользуется (v2 расширяет состав — см. RESEARCH_IDENTITY_DESIGN.md) |

## 8. Известные ограничения совместимости (честная граница)

| Ограничение | Источник | Влияние на пользовательские стратегии |
|---|---|---|
| Стратегический выход = SELL-сигнал | strategy_runner.py:53-103 | произвольные правила выхода (трейлинг/время/частичная фиксация) движком не поддерживаются; нужны новые принятые блоки (B8) |
| Один инструмент на прогон | EngineConfig (figi/ticker — скаляры) | мульти-инструментальные стратегии не исполняются (G8) |
| LONG-only сайзинг | strategy_risk.py:463 | SELL = выход/стоп-сигнал, шорта нет |
| SL обязателен, TP опционален | models.py:375-382; execution.py:327-329 | стратегии «без стопа» несовместимы с движком (Stage D блокирует вход без защитного стопа) |
| Решение = выбор вход/выход на закрытии | event_engine.py:12-18 | внутри-свечные решения (кроме защитных стопов) невозможны |
|calendar вне Stage G схемы v1 | models.py:417 (объект) | календарь задаётся только через конфигурацию фида (G.2 calendar_mode) — для реальных данных фид обязан нести календарь |
| activation_mode не проверяется движком | engine.py (нет проверки) | исследовать можно REGRESSION_ONLY стратегию; торговля остаётся за require_trading_ready — зафиксировать как ОСОЗНАННОЕ свойство (B3) |

## 9. Ответ на вопросы ТЗ §4D (сводка)

* **какой интерфейс реализовать** — Stage A `Strategy` (§3, детально
  STRATEGY_RUNTIME_CONTRACT.md §1);
* **какие данные на каждом шаге** — EntrySignalInput: срез [0..i] +
  close(i), drop_incomplete=False (§4, STRATEGY_RUNTIME_CONTRACT.md §2);
* **как возвращается сигнал** — Signal BUY/SELL/HOLD → EntryEvaluation →
  отложенное исполнение на open(i+1) (§4);
* **как передаются параметры** — только StrategyConfig (+config_hash);
  прямой передачи в движок нет (§5);
* **состояние между свечами** — Stage B менеджер, memory-режим в движке,
  привязка к config_hash (STRATEGY_RUNTIME_CONTRACT.md §5);
* **одинаковая семантика последовательного прогона** — детерминизм
  движка §6 STRATEGY_RUNTIME_CONTRACT.md;
* **изоляция независимых запусков** — свежие компоненты + memory-store +
  атрибуция + sidecar (STRATEGY_RUNTIME_CONTRACT.md §7);
* **единый контракт Runtime↔Research** — уже принят (Stage A–C);
  H.1 фиксирует его как обязательный (STRATEGY_RUNTIME_CONTRACT.md §0).

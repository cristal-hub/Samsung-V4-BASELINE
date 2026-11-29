# SAMSUNG V4 — STAGE G.1 — ENTRY PARAMETER AUDIT

Специальный глубокий аудит группы ENTRY (ТЗ G.1 §4.A, §6: «Особенно
внимательно проверить ENTRY»). READ-ONLY; все утверждения подтверждены
фактическим кодом принятого состояния `bfe8f54ee19c69a94d5b126c9e166ee
8e467a8fd`.

## 1. Где физически существуют параметры входа

Параметры входа Samsung V4 существуют в ТРЁХ независимых носителях:

### 1.1 Контрактный носитель исторического движка — legacy-адаптер Stage A

| Носитель | Файл | Строки | Состав |
|---|---|---|---|
| Базовые значения | `strategies/legacy_samsung_v4/params.json` | `shared_params`: 5–17 | 11 параметров: MA_FAST_PERIOD=9, MA_SLOW_PERIOD=21, TREND_FILTER_MA_PERIOD=100, BB_PERIOD=20, BB_STD_DEV=2, RSI_PERIOD=14, RSI_OVERBOUGHT=70, RSI_OVERSOLD=30, MIN_CANDLES_FOR_SIGNAL=60, ADX_PERIOD=14, VOLUME_CONFIRMATION_WINDOW=20 |
| Исторические профили | `strategies/legacy_samsung_v4/profiles.py` | PROFILES: 48–82; PROFILE_KEYS: 35–45 | 3 профиля (SANDBOX_TEST / TECH_CHECK / CONSERVATIVE), каждый переопределяет 9 ключей; уникальные для профилей параметры: ADX_TREND_THRESHOLD (15/20/25), ADX_HYSTERESIS_CANDLES (1/1/2), VOLUME_SPIKE_FACTOR (0.0/1.0/1.5) |
| Спецификации/валидация | `strategies/legacy_samsung_v4/schema.py` | legacy_param_specs(): 39–107; validate_params(): 114–145 | 14 ParamSpec (полный список выше + 3 профильных); fail-closed: инверсия RSI-порогов — ошибка (:137–143), равенство порогов допустимо (T-16), MIN_CANDLES vs TREND_FILTER сознательно не проверяется (T-17, :120–123) |

ИТОГО: **14 уникальных параметров входа** (11 базовых + 3 профильных).
Это ровно тот набор, которым baseline `config.py` управляет поведением
входного сигнала, плюс VOLUME_CONFIRMATION_WINDOW (schema.py:39–46,
docstring подтверждает соответствие).

### 1.2 Live-носитель — config.py работающего бота

Те же имена в `config.py` (базовые :64–73, :121) + переключатель веток
`PROFILE` (:76). На HEAD активна ветка `PROFILE = "FORCE_TRADE"`
(:78–87), переопределяющая 9 значений: ADX_TREND_THRESHOLD=5,
ADX_HYSTERESIS_CANDLES=1, VOLUME_SPIKE_FACTOR=0.0, MA_FAST_PERIOD=2,
MA_SLOW_PERIOD=3, TREND_FILTER_MA_PERIOD=5, RSI_OVERSOLD=50,
RSI_OVERBOUGHT=50, MIN_CANDLES_FOR_SIGNAL=10. Ветки SANDBOX_TEST /
TECH_CHECK / CONSERVATIVE (:88–117) дублируют значения исторических
профилей Stage A (идентичность — принятый тест G-5 Stage A).

Эффективные значения live при FORCE_TRADE = смесь ветки и базовых:
параметры BB_PERIOD, BB_STD_DEV, RSI_PERIOD, ADX_PERIOD,
VOLUME_CONFIRMATION_WINDOW всегда из базовой секции (ветка их не
переопределяет).

### 1.3 Механизм Stage G — strategy_profiles

Проверено по коду: `strategy_profiles/models.py:59–80` —
STRATEGY_PARAMETER_KEYS + RUN_PARAMETER_KEYS; **ни одного ENTRY-имени
нет**. `validation.py:71–81`: неполный набор = ошибка, НЕИЗВЕСТНЫЙ
ключ = ошибка (fail-closed). Следствие: параметры входа не просто «не
покрыты» — они СТРУКТУРНО не могут появиться в схеме v1 без
согласованного расширения схемы (новая версия).

## 2. Как параметры входа доходят до исторического движка (фактическая цепочка)

```
profiles.build_regression_params(profile_name)      profiles.py:102–116
  = shared_params() (params.json) + PROFILES[name]  (базовые затем профильные)
        │
        ▼
LegacySamsungV4Strategy.build_regression_config(profile_name)
  strategies/legacy_samsung_v4/strategy.py:132–160
  validate_params → normalize_params → compute_config_hash
  → StrategyConfig(strategy_id, strategy_version, params,
                   config_hash, origin="regression_harness",
                   metadata={profile, params_source})     :149–160
        │
        ▼
BacktestEngine(strategy=…, strategy_config=…, engine_config=…, feed=…)
  historical_engine/engine.py:110–138
        │
        ▼
StrategyRunner.evaluate_entry_signal()                strategy_runner.py:223–244
  EntrySignalInput(figi=engine_config.figi, ticker=engine_config.ticker,
                   candles=срез[0..i], last_price=close(i),
                   drop_incomplete=False)
  → EntryEvaluationRunner.evaluate(strategy, config=StrategyConfig, …)
        │                                             strategy_contracts.py:761–…
        ▼
LegacySamsungV4Strategy.evaluate_entry(signal_input, config)
  strategies/legacy_samsung_v4/strategy.py:178–228
  → _legacy_get_signal(config.params, candles, last_price)   :232–253
     import config as legacy_config; import strategy as legacy_strategy_module
     with _override_legacy_config(params):            :66–95
         setattr(config, name, value) для каждого из 14 параметров
         → StrategyManager().get_signal(candles, price)      :247–253
```

Ключевые факты (каждый — проверенная строка):

1. **Единственный легальный путь** параметров входа в движок —
   `build_regression_config(profile_name)`. Любая StrategyConfig с
   origin ≠ "regression_harness" отклоняется адаптером fail-closed
   (get_config: strategies/legacy_samsung_v4/strategy.py:162–174;
   evaluate_entry: :186–194).
2. **EngineConfig НЕ участвует во входе**: StrategyRunner берёт из него
   только figi/ticker для идентичности входного объекта
   (strategy_runner.py:233–235). Все пороги/периоды — из
   StrategyConfig.params.
3. **Параметры применяются временно и атомарно**: `_override_legacy_config`
   сохраняет исходные атрибуты модуля config и восстанавливает их в
   finally (:80–95); файл config.py не изменяется.
4. **Стратегическая логика входа не копируется**: вызывается оригинальный
   baseline StrategyManager (strategy.py:248–253).
5. **Идентичность набора входных параметров в отчёте** —
   StrategyConfig.config_hash (report.py:171); имя legacy-профиля живёт
   в StrategyConfig.metadata["profile"] (adapter :155–158) и
   Signal.metadata["profile"] (adapter :224–227), но в
   EntryEvaluation.diagnostics НЕ копируется (strategy_contracts.py:867–872
   переносит только signal_reason/direction/ticker) и в отчёт движка не
   попадает.

## 3. Ответ на главный вопрос по ENTRY

**Какие параметры Entry пока не охвачены Stage G? — ВСЕ 14.**

| № | Parameter ID | Базовое (params.json) | SANDBOX_TEST | TECH_CHECK | CONSERVATIVE | Потребитель (strategy.py) |
|---|---|---|---|---|---|---|
| 1 | MA_FAST_PERIOD | 9 | 5 | 9 | 9 | :261–263 |
| 2 | MA_SLOW_PERIOD | 21 | 13 | 21 | 21 | :266–268 |
| 3 | TREND_FILTER_MA_PERIOD | 100 | 50 | 100 | 100 | :231–236 |
| 4 | BB_PERIOD | 20 | 20 | 20 | 20 | :317,320–323 |
| 5 | BB_STD_DEV | 2 | 2 | 2 | 2 | :323 |
| 6 | RSI_PERIOD | 14 | 14 | 14 | 14 | :317,326–329 |
| 7 | RSI_OVERSOLD | 30 | 40 | 30 | 30 | :355 |
| 8 | RSI_OVERBOUGHT | 70 | 60 | 70 | 70 | :371 |
| 9 | MIN_CANDLES_FOR_SIGNAL | 60 | 60 | 60 | 60 | :32,:197 |
| 10 | ADX_PERIOD | 14 | 14 | 14 | 14 | :58,65,71 |
| 11 | ADX_TREND_THRESHOLD | — (нет в shared) | 15 | 20 | 25 | :93 |
| 12 | ADX_HYSTERESIS_CANDLES | — (нет в shared) | 1 | 1 | 2 | :84,87,147 |
| 13 | VOLUME_SPIKE_FACTOR | — (нет в shared) | 0.0 | 1.0 | 1.5 | :458 |
| 14 | VOLUME_CONFIRMATION_WINDOW | 20 | 20 | 20 | 20 | :439–441 |

При этом **вход уже имеет собственный работающий профильный механизм** —
Stage A (params.json + profiles.py + build_regression_config): он
используется принятыми тестами Stage E/F (интеграционный тест legacy-
регрессии) и НЕ пересекается с Stage G (PROFILE_SWITCHING_DESIGN.md §7
принятого Stage G фиксирует раздельность контуров). Пробел — не в
отсутствии переключателя входа, а в ОТСУТСТВИИ ЕДИНОГО профиля,
который одновременно задавал бы вход (Stage A-контур) и
Exit/Risk/Execution/run-setup (Stage G-контур).

## 4. Почему вход не был включён в Stage G (проверка обоснования)

Обоснование Stage G (models.py:29–33): «стратегия входа зафиксирована
принятым контрактом Stage A (legacy-адаптер читает params.json/
profiles.py; точки инъекции внешних параметров в принятом коде нет)».

Проверка по коду ПОДТВЕРЖДАЕТ обоснование:

* единственный легальный конструктор конфигурации — build_regression_config
  с жёстким origin='regression_harness' (fail-closed);
* StrategyConfig создаётся только через Stage A-валидацию
  (validate_params → normalize_params → compute_config_hash);
* передача «сырых» параметров входа мимо этого пути (например, прямой
  StrategyConfig(..., origin='regression_harness')) технически возможна
  на уровне Python, но является ОБХОДОМ принятой валидации Stage A —
  архитектурно запрещённый вариант (см. ARCHITECTURE_OPTIONS.md,
  отклонённая суб-опция в Варианте A);
* изменение адаптера/params.json/profiles.py = изменение принятого
  Stage A (ЗАПРЕЩЕНО ТЗ G.1 §1, §16).

## 5. Что потребуется для покрытия ENTRY (минимум, без изменения Stage A–F/G)

Минимальный безопасный путь (детали — RECOMMENDED_ARCHITECTURE.md):
адаптер исследовательского прогона, который по ЕДИНОМУ идентификатору
исследования возвращает ПАРУ принятых объектов:

```
ResearchRunSpec (новый, только для Stage H harness)
   ├─ profile_id            → strategy_profiles.resolve_profile(id)  [ПРИНЯТЫЙ Stage G API]
   │                          → ResolvedProfile.to_engine_config()    [ПРИНЯТЫЙ API]
   └─ legacy_profile_name   → LegacySamsungV4Strategy
                               .build_regression_config(name)        [ПРИНЯТЫЙ Stage A API]
                               → StrategyConfig
        │
        ▼
BacktestEngine(strategy=adapter, strategy_config=…, engine_config=…, feed=…)
   + identity sidecar: {profile identity-block} ∪ {strategy_config_hash,
     legacy_profile_name, data_sha256}
```

* Ноль изменений Stage A–F и Stage G: используются только публичные,
  уже принятые API обоих контуров.
* Валидация входа остаётся в Stage A (schema.py), валидация симуляции —
  в Stage E/G; дублирования правил нет.
* Ограничение: значения входа ограничены тремя принятыми историческими
  профилями (SANDBOX_TEST / TECH_CHECK / CONSERVATIVE). Это
  СОЗНАТЕЛЬНОЕ ограничение, соответствующее принципу «не подбирать
  новые значения» (ТЗ G.1 §11–12): новые наборы входных значений —
  предмет отдельного будущего этапа (как новый curator-набор в
  profiles.py по процедуре приёмки, либо расширение контракта Stage A —
  вне рамок G.1).

## 6. Риски, связанные с ENTRY, о которых должен знать Stage H

1. **Конфигурация входа ≠ EngineConfig**: два независимых хеша
   (strategy_config_hash и engine_config_sha256). Сравнение прогонов
   корректно только при совпадении ОБОИХ (+ data_sha256). Отчёт движка
   содержит оба (report.py:168,171), но НЕ содержит имени legacy-
   профиля — его несёт только sidecar харнеса.
2. **ADX-состояние legacy-стратегии**: StrategyManager держит
   гистерезис режима в экземпляре (strategy.py:34–43). Движок создаёт
   StrategyRunner на каждый сегмент, адаптер — новый StrategyManager на
   каждый вызов `_legacy_get_signal` (adapter :248) — то есть состояние
   ADX НЕ переносится между свечами в текущем принятом пути. Это
   принятая семантика Stage E/F (регрессионная идентичность), но для
   Stage H это свойство прогона, которое надо учитывать при
   интерпретации результатов (не дефект; изменению не подлежит).
   Примечание: это поведение зафиксировано принятой интеграцией Stage E
   (legacy-регрессионный тест) и Stage F матрицей (интерпретация
   сигнала — EXACT PARITY по контракту, вызов идентичен).
3. **Канал данных входа**: live получает DataFrame из API с
   drop_incomplete=True; движок строит детерминированный срез [0..i] с
   drop_incomplete=False (strategy_runner.py:238) — различие канала
   доставки задокументировано Stage F (EXACT PARITY по информационному
   множеству).

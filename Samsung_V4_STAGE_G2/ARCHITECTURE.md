# SAMSUNG V4 — STAGE G.2 — ARCHITECTURE

Фактическая схема интеграции Stage A + Stage G + Stage E/E.1 через отдельный
Research Run Adapter (ВАРИАНТ B из Stage G.1). Всё новое — только слой
композиции и sidecar; принятые модули используются через публичные API.

## 1. Место слоя в архитектуре

```
┌───────────────────────────────────────────────────────────────────────┐
│ НОВОЕ (Stage G.2) — слой исследования                                  │
│                                                                        │
│  ResearchRunSpec (frozen, валидирован)                                 │
│        │                                                               │
│        ▼                                                               │
│  run_research(spec, feed, *, sidecar_dir, registry=None)               │
│        │  (research/run_adapter.py)                                    │
│        │                                                               │
│  identity sidecar: canonical JSON, атомарная запись                    │
│  ResearchRunResult: report + run_id + sidecar + identity               │
└───────────┬────────────────────────────────────────────────────────────┘
            │ только публичные принятые API
            ▼
┌───────────────────────────────────────────────────────────────────────┐
│ ПРИНЯТЫЕ ЭТАПЫ (без изменений)                                         │
│                                                                        │
│  [Stage G] strategy_profiles.resolver.resolve_profile(profile_id)      │
│              -> ResolvedProfile (frozen; fail-closed; fingerprint)     │
│              -> ResolvedProfile.to_engine_config() -> EngineConfig     │
│                 (calendar=None — канонический fingerprint Stage G)     │
│  [Stage A] LegacySamsungV4Strategy().build_regression_config(name)     │
│              -> StrategyConfig (origin='regression_harness';           │
│                 validate + normalize + config_hash)                    │
│  [Stage E.1] validate_feed_engine_config_consistency(cfg_feed, cfg)    │
│  [Stage E]  BacktestEngine(strategy, strategy_config,                  │
│                             engine_config, feed).run_full() -> report  │
│  [Stage E]  HistoricalDataFeed (собран ЗАРАНЕЕ харнесом; адаптер       │
│             данные НЕ загружает — сети нет)                            │
└───────────────────────────────────────────────────────────────────────┘
```

## 2. Поток run_research (ТЗ §6, шаги 1-10)

| Шаг | Реализация | Отказ (fail-closed) |
|---|---|---|
| 1. Проверить spec | `spec.validate()` повторно; точный тип | ResearchSpecError |
| 2. Проверить фид | `type(feed) is HistoricalDataFeed` | ResearchCompatibilityError |
| 3. Профиль Stage G | `resolve_profile(spec.engine_profile_id, registry)` | UnknownProfileError/ProfileError (БЕЗ fallback) |
| 4. EngineConfig | `resolved.to_engine_config()` (calendar=None) | ProfileCompatibilityError (принятый конструктор) |
| 5a. spec == профиль | figi/ticker/initial_cash/lot_size/contract_multiplier — точное равенство | ResearchCompatibilityError (перечень всех расхождений) |
| 5b. Конфигурация входа | `LegacySamsungV4Strategy().build_regression_config(spec.legacy_entry_profile)` | ValueError/StrategyConfigError Stage A |
| 5c. Фид vs spec | figi/ticker фида | ResearchCompatibilityError |
| 5d. Календарный режим | spec-режим обязан совпадать с фактом; sha — с ожидаемым | ResearchCompatibilityError |
| 5e. Идентичность данных | `feed.data_sha256` обязателен; `spec.data_sha256_expected` — точное равенство | ResearchCompatibilityError |
| 6. Финальная конфигурация | ABSENT: `to_engine_config()`; PRESENT: принятый конструктор + calendar фида; затем `validate_feed_engine_config_consistency(final, feed)` | EngineConfigError (Stage E.1) |
| 6b. Инвариант Stage G | `resolved.resolved_config_hash == base_cfg.config_sha256()` | ProfileCompatibilityError |
| 7. Движок | `BacktestEngine(...)` (повторная принятая проверка консистентности) | EngineConfigError |
| 8. Прогон | `engine.run_full()` | DataFeedError/EngineError Stage E |
| 9. Sidecar | identity core + run_id + created_at; атомарная запись | ResearchSidecarError |
| 10. Результат | `ResearchRunResult(report, run_id, sidecar, sidecar_path, identity, spec_fingerprint, adapter_version)` | — |

При ЛЮБОМ отказе sidecar не создаётся, файл не пишется, частичного
результата нет. Принятый реестр Stage G и фид не повреждаются (проверено
тестом `test_fail_closed_leaves_no_sidecar_and_registry_intact`).

## 3. Границы копирования

Адаптер НЕ копирует: разрешение профилей (Stage G), валидацию/нормализацию
параметров и генерацию сигналов (Stage A + baseline strategy.py), конвейер
свечей/риск/исполнение/отчёт (Stage E/D). Из новых модулей только:
композиция вызовов, cross-check'и, sidecar, строгая валидация spec.

## 4. Данные и календарь

- Данные: фид собирается харнесом ЗАРАНЕЕ принятым конвейером
  (`HistoricalDataFeed.from_candles/from_dataframe`); адаптер не выполняет
  сетевых операций и не загружает данные (ТЗ §3). `data_sha256` фида —
  обязательная идентичность (без неё отказ).
- Календарь (ТЗ §9): схема Stage G НЕ расширена. Режимы spec:
  `ABSENT` — фид и конфигурация без календаря; `PRESENT` — календарь берётся
  ТОЛЬКО из принятой конфигурации фида (`feed.engine_config.calendar`,
  точный тип TradingCalendar) и передаётся в финальную EngineConfig через
  принятый конструктор. `calendar_sha256` (включает представление часового
  пояса) входит в engine_config_sha256 и в identity core; ожидаемый sha
  можно зафиксировать в spec (`calendar_sha256_expected`) — расхождение
  отклоняет прогон. Параллельная сборка календаря адаптером отсутствует.

## 5. Задокументированные отличия от буквы ТЗ §6

1. **Шаг 3 (to_engine_config) и §9 (календарь)**: `to_engine_config()`
   канонически возвращает `calendar=None` (схема Stage G v1 не содержит
   календаря; расширять её запрещено ТЗ §9). В режиме PRESENT финальная
   EngineConfig собирается принятым конструктором со значениями полей
   ТОЛЬКО из `to_engine_config()` + calendar фида. Двойная запись в
   sidecar: `resolved_config_hash` (fingerprint Stage G, calendar=None) и
   `engine_config_sha256` (фактическая конфигурация прогона, включая
   calendar_sha256). Проверка консистентности Stage E.1 выполняется против
   ФИНАЛЬНОЙ конфигурации (иначе честный календарный прогон был бы
   отклонён ложноположительно: feed=PRESENT != engine=ABSENT).
2. **Сигнатура**: `run_research(spec, feed, *, sidecar_dir, registry=None)`
   — `sidecar_dir` обязателен (каждый успешный прогон обязан иметь
   идентификационную запись, ТЗ §7), `registry` — то же необязательное
   умолчание, что у принятого `resolve_profile` (None = DEFAULT_REGISTRY).
3. **build_regression_config** — метод принятого класса
   `LegacySamsungV4Strategy` (публичный путь Stage A, как в принятых
   тестах Stage E/F), а не отдельная функция.

## 6. Почему это минимально и надёжно (ТЗ G.1 §12)

- Ни один принятый файл не изменён; вся интеграция — новый слой.
- Fail-closed на каждом шаге; ни одного «разумного умолчания».
- Двойные fingerprint'ы (профиль Stage G + фактическая конфигурация) дают
  и сравнимость, и диагностику (IDENTITY_DESIGN.md).
- Тестовый контур: 82 теста, включая побитовый parity с прямым путём и
  физическую блокировку сокетов.

## 7. Чего НЕТ в G.2 (сознательно)

- Нет оптимизатора/подбора параметров/перебора (ТЗ §12).
- Нет сегментных обёрток IS/VALIDATION/OOS (принятый `run_segments`
  доступен харнесу Stage H напрямую).
- Нет интеграции с торговым ботом, LIVE/SANDBOX-исполнения, брокера.
- Нет исправления ADX hysteresis (ТЗ §8: Stage A не изменяется; аудит и
  ограничение задокументированы).
- Нет нового календарного механизма (используется принятый Stage E.1).
- Нет новых параметров без потребителей (ТЗ G.1 §12).

# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

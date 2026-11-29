# SAMSUNG V4 — STAGE G.2 — RESEARCH RUN ADAPTER & HISTORICAL PIPELINE INTEGRATION

Тип этапа: CONTROLLED IMPLEMENTATION / RESEARCH ONLY.

Реализован ВАРИАНТ B, рекомендованный Stage G.1 (RECOMMENDED_ARCHITECTURE.md):
**Strategy Profile (Stage G) + отдельный Research Run Adapter (новый слой
композиции) + принятый исторический движок (Stage E/E.1)**.

Принятые Stage A–F, Stage G и рабочий candidate НЕ изменены (доказательство —
NO_CHANGES_STAGE_A_F_G_PROOF.txt). Реализации принятых модулей не копировались;
адаптер соединяет только их публичные API.

## 1. Что сделано

| Компонент | Файл | Назначение |
|---|---|---|
| ResearchRunSpec | `candidate/research/run_spec.py` | Единый объект описания полного исторического прогона (ТЗ §5): профиль Stage G, профиль входа Stage A, идентичность инструмента, календарный режим, идентичность данных, версия схемы. Полная валидация, fail-closed, никаких умолчаний. |
| Research Run Adapter | `candidate/research/run_adapter.py` | Публичный API `run_research(spec, feed, *, sidecar_dir, registry=None)` (ТЗ §6): resolver Stage G → `ResolvedProfile.to_engine_config()` → `build_regression_config(profile)` Stage A → проверки совместимости → принятый `BacktestEngine` → `run_full()` → identity sidecar. |
| Identity sidecar | `candidate/research/identity_sidecar.py` | Канонический JSON sidecar (ТЗ §7): identity-ядро (детерминированные хеши конфигураций) + метаданные экземпляра + связь с отчётом (engine run_id + report_sha256). Атомарная запись, перезапись запрещена. |
| Валидация | `candidate/research/validation.py` | Иерархия исключений ResearchError и строгие валидаторы (только stdlib). |
| Тесты | `candidate/tests/test_research_run_spec.py` (39), `test_research_run_adapter.py` (19), `test_research_identity.py` (17), `test_research_adx_semantics.py` (7) | 82 новых теста: spec, adapter, baseline parity, identity, ADX hysteresis. Каждый тест запрещает создание сокетов (автофикстура) — сеть физически недоступна. |

Последовательность адаптера (ТЗ §6) реализована в точности, кроме одного
задокументированного отличия: календарь (Stage E.1) не входит в схему Stage G,
поэтому `to_engine_config()` канонически возвращает `calendar=None`. При
`calendar_mode=PRESENT` финальная EngineConfig собирается ПРИНЯТЫМ
конструктором EngineConfig со всеми значениями из `to_engine_config()` и
календарём, взятым ИЗ принятой конфигурации фида (единственный источник,
ТЗ §9). Fingerprint Stage G (`resolved_config_hash`, calendar=None)
сохраняется в sidecar отдельным полем. Подробнее — ARCHITECTURE.md §5.

## 2. Архитектура (кратко; полная — ARCHITECTURE.md)

```
ResearchRunSpec ──> run_research(spec, feed, sidecar_dir, registry)
                      │
                      ├─ strategy_profiles.resolver.resolve_profile()   [Stage G, принят]
                      │     └─ ResolvedProfile.to_engine_config()       [Stage G, принят]
                      ├─ LegacySamsungV4Strategy()
                      │     .build_regression_config(profile)           [Stage A, принят]
                      ├─ validate_feed_engine_config_consistency()      [Stage E.1, принят]
                      ├─ BacktestEngine(strategy, strategy_config,
                      │                engine_config, feed)             [Stage E, принят]
                      ├─ engine.run_full()                              [Stage E, принят]
                      └─ identity sidecar (canonical JSON)              [НОВОЕ, Stage G.2]
                            -> ResearchRunResult(report, run_id, sidecar,
                                                 sidecar_path, identity, ...)
```

## 3. Baseline parity (ТЗ §10.C) — ПОДТВЕРЖДЁН

Прямой запуск принятого Stage E (resolve_profile → to_engine_config →
build_regression_config → BacktestEngine.run_full) и запуск через адаптер при
полностью одинаковых настройках дают **побитово идентичные отчёты**:
`report_sha256 == 133477f4168a677ffd0f4d2e3e39b6daefb16458409de8dfd80ae25b12bef7b9`
для обоих путей (детерминированная серия 200 свечей, профиль BASELINE +
SANDBOX_TEST, 7 сделок: входы/выходы, комиссии 596.89, проскальзывание 298.44,
PnL, equity, метрики — всё идентично). Тест:
`tests/test_research_run_adapter.py::TestBaselineParity`.

## 4. ADX hysteresis аудит (ТЗ §8) — выполнен

- **ADX behavior verified** (проверено и подтверждено):
  1) адаптер Stage A создаёт новый `StrategyManager()` при каждом вызове
  (`strategies/legacy_samsung_v4/strategy.py:247-253`) — состояние ADX
  hysteresis (`strategy.py:34-43`) не переносится между свечами прогона;
  2) для профилей с `ADX_HYSTERESIS_CANDLES=1` (SANDBOX_TEST, TECH_CHECK)
  последовательность режимов эквивалентна поведению постоянного менеджера —
  различий нет (исполненное доказательство на детерминированной серии);
  3) исторический движок воспроизводит фактическое поведение принятого
  адаптера (parity + прямой тест решений).
- **ADX behavior limitation** (ограничение зафиксировано, НЕ скрывается):
  для профилей с `ADX_HYSTERESIS_CANDLES>=2` (CONSERVATIVE=2)
  последовательность режимов отличается от «ожидаемой» при сохранении
  состояния: fresh-менеджер меняет режим немедленно (ветка «первый режим
  после запуска», `strategy.py:103-114`), постоянный менеджер требует серии
  подтверждений новых свечей (`strategy.py:140-170`). На синтетическом
  сценарии различия режимов на свечах [71, 78, 87, 96, 102]; в каждой такой
  свече оценивается РАЗНОЕ правило входа (MA-ветка vs BB+RSI-ветка). Бот-режим
  (persistent) без правки Stage A воспроизводить нельзя.
- **Stage H readiness regarding ADX**: ограничение НЕ блокирует конвейер для
  профилей с hysteresis=1; для CONSERVATIVE (и любых будущих профилей с
  hysteresis>=2) исследования переходных зон ADX несут документированное
  искажение. Устранение требует отдельного этапа с правкой Stage A
  (минимальная схема — ADX_HYSTERESIS_AUDIT.md, вопрос 7). В рамках G.2
  Stage A не изменялся (ТЗ §8 запрет).

## 5. Статус готовности к Stage H: **CONDITIONALLY READY**

Адаптер принят технически: все критерии приёмки ТЗ §13 выполнены (см. §6),
baseline parity побитовый, identity/данные/календарь проверены, регрессия
принятых этапов чистая (1312→1394 без потери ни одного теста). Статус не
READY из-за документированного ADX-ограничения (§4): готовность к
исследованию — CONDITIONALLY READY с точной областью действия:

| Сфера | Статус |
|---|---|
| Профили входа SANDBOX_TEST, TECH_CHECK (hysteresis=1) | READY — воспроизводимый конвейер, паритет побитовый, ограничений не выявлено |
| Профиль CONSERVATIVE (hysteresis=2) и любые будущие профили с hysteresis>=2 | CONDITIONAL — конвейер работает, но режим ADX в переходных зонах отличается от persistent-бота; выводы таких исследований обязаны нести эту оговорку |
| Исследование прибыльности (profitability research) | ЗАПРЕЩЕНО на этом этапе (ТЗ §1, §16): сначала достоверный конвейер — отдельный этап |

## 6. Критерии приёмки (ТЗ §13) — все выполнены

1. Создан отдельный пакет `research/` — да, 5 модулей.
2. Реализован ResearchRunSpec — да (строгая валидация, fail-closed).
3. Реализован `run_research()` — да (шаги §6 1-10).
4. Используются публичные API Stage A, G, E — да; копий реализаций нет.
5. Получается полноценный результат исторического прогона — да (`run_full()`).
6. Создаётся корректный identity sidecar — да (canonical JSON, атомарно).
7. Подтверждена baseline parity — да, побитово (report_sha256).
8. Проверена идентичность исторических данных — да (data_sha256 обязателен,
   сверяется с ожидаемым; данные без идентичности — отказ).
9. Проверена идентичность календаря — да (calendar_sha256 в spec и sidecar;
   несоответствие — отказ; скрытая замена запрещена).
10. Выполнен отдельный аудит ADX hysteresis — да (ADX_HYSTERESIS_AUDIT.md +
    7 исполняемых тестов).
11. Нет изменений Stage A–G и candidate — да (212/212 файлов неизменны).
12. Нет сетевых и брокерских вызовов — да (скан импортов/токенов чист; тесты
    блокируют сокеты).
13. Нет реальных или виртуальных ордеров — да (только accepted BacktestEngine
    на синтетике; broker/LIVE/SANDBOX отсутствуют; FORCE_TRADE не существует).
14. Все новые тесты проходят — да (82/82; полный набор: canonical 1394,
    full 1914, exit 0 на Python 3.11.6 и 3.12.16).
15. Regression-проверки принятых этапов не показывают новых ошибок — да
    (0 потерянных тестов; сравнение ID: 1312 ⊂ 1394, +82 новых).

## 7. Ограничения (честно)

1. ADX hysteresis для hysteresis>=2 профилей — см. §4; Stage A не изменялся.
2. Календарь передаётся через конфигурацию фида (см. §1); при
   `expected_candle_interval_seconds=None` (значение профиля BASELINE)
   календарь участвует в идентичности, но не в классификации пропусков
   (принятое поведение Stage E.1; не расширялось).
3. Сегментные прогоны (IS/VALIDATION/OOS через `run_segments`) не
   обёрнуты адаптером — минимальность (ТЗ §4: «не создавать избыточную
   архитектуру»); принятый API доступен харнесу Stage H напрямую.
4. `run_research` требует существующий каталог `sidecar_dir` и отклоняет
   перезапись sidecar — fail-closed, без тихой автосоздаваемой структуры.
5. ResearchRunSpec содержит копии инструментальных полей (figi/ticker/
   initial_cash/lot_size/contract_multiplier) как ЗАЯВЛЕННУЮ идентичность,
   сверяемую с профилем Stage G на равенство (ТЗ §5 требует оба требования:
   поля обязательны и дублирование источника параметров запрещено; профиль
   остаётся единственным источником значений движка).

## 8. Состав поставки

```
Samsung_V4_STAGE_G2/
├── README_STAGE_G2.md
├── ARCHITECTURE.md
├── RESEARCH_RUN_SPEC.md
├── ADX_HYSTERESIS_AUDIT.md
├── IDENTITY_DESIGN.md
├── TEST_RESULTS.txt
├── NO_CHANGES_STAGE_A_F_G_PROOF.txt
├── NO_LIVE_NO_NETWORK_PROOF.txt
├── SHA256_MANIFEST.txt
└── candidate/
    ├── research/{__init__.py, run_spec.py, run_adapter.py,
    │              identity_sidecar.py, validation.py}
    └── tests/{test_research_run_spec.py, test_research_run_adapter.py,
                test_research_identity.py, test_research_adx_semantics.py}
```

# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO REAL MONEY.
# NO BROKER. NO NETWORK. NO HISTORICAL DATA DOWNLOADS. NO OPTIMIZATION.
# NO FORCE_TRADE. OFFLINE ONLY.

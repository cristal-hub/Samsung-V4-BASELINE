# SAMSUNG V4 — STAGE G.1 — PROFILE SCOPE & HISTORICAL RESEARCH INTEGRATION GAP REVIEW

Тип этапа: ARCHITECTURE REVIEW / READ-ONLY DIAGNOSTIC. Реализация
запрещена и не выполнялась: ни один файл исходников не изменён,
новых рабочих модулей не создано. Разрешённые артефакты — только
документация Stage G.1 (этот пакет) и диагностические проверки.

## 1. Источники и фиксация версий (ТЗ §2)

| Источник | Фиксация |
|---|---|
| GitHub main HEAD (Samsung-V4-BASELINE) | `bfe8f54ee19c69a94d5b126c9e166ee8e467a8fd` — принятый Stage G (fetch выполнен заново; HEAD не считался автоматически равным ранее проверенной версии) |
| Принятый Stage F | `7ab2b360388535914a9e3206890860d67dd17fb8` — родительский коммит |
| Diff F → G | 21 файл, ТОЛЬКО добавления; Stage A–F не изменены принятым Stage G (git diff --name-status: 0 M, 0 D) |
| Stage G | `Samsung_V4_STAGE_G/` @ `bfe8f54…` — 12 документов + candidate/strategy_profiles/ (6 файлов) + candidate/tests/test_stage_g_* (3 файла) |
| Исходный candidate | `candidate/` @ `bfe8f54…` (working bot) |
| Stage E / E.1 | `Samsung_V4_STAGE_E/`, `Samsung_V4_STAGE_E1/` @ `bfe8f54…` |
| Stage D | `Samsung_V4_STAGE_D/candidate/strategy_risk.py` @ `bfe8f54…` |
| MOEX Historical Lab | только контекст будущего исследовательского контура; не использовался |

Рабочая копия для чтения: локальный merge принятых снимков, верифицирован
побайтно против `bfe8f54…`: **196 файлов исходников — 0 различий**
(NO_CHANGES_STAGE_A_F_G_PROOF.txt).

Состав Stage G проверен против кода: strategy_profiles/{__init__, models,
registry, resolver, validation, manifest}.py; тесты test_stage_g_{profiles,
switching,parity}.py (46 тестов); PARAMETER_INVENTORY/PROFILE_SCHEMA/
PROFILE_SWITCHING_DESIGN/ARCHITECTURE_AUDIT/PARITY_REPORT.md.

## 2. Однозначные ответы (ТЗ §15)

### 2.1 Охватывает ли Stage G всю стратегию?

**НЕТ.** Stage G покрывает ровно 13 параметров EngineConfig
(historical_engine/models.py:404–417): Exit (stop_loss_fraction,
take_profit_fraction), Risk (risk_per_trade_fraction,
max_position_notional_fraction), Execution (commission_rate,
slippage_rate) + 7 run-setup (figi, ticker, initial_cash, lot_size,
contract_multiplier, expected_candle_interval_seconds, gap_policy).

* Параметры входа: **0 из 14** контрактных (все в Stage A-контуре:
  params.json + profiles.py; strategy_profiles/models.py:59–80 не
  содержит ни одного ENTRY-имени; validation.py:77–81 отклоняет
  неизвестные ключи fail-closed).
* Live-бот (config.py, ~50+ параметров): не охвачен вообще — контур
  принятых live-модулей, механизм Stage G его не изменяет.
* calendar (Stage E.1) — вне схемы v1 (осознанное решение Stage G).
* Подтверждение заявлений Stage G: состав 13 параметров и состав
  исключений в PARAMETER_INVENTORY.md Stage G ПОДТВЕРЖДЕНЫ кодом.

### 2.2 Какие группы параметров пока не охвачены?

| Группа | Не охвачено | Статус |
|---|---|---|
| ENTRY | ВСЕ 14 контрактных параметров входа (MA 9/21, MA100-фильтр, BB 20/2, RSI 14/30/70, MIN_CANDLES 60, ADX 14 + профильные ADX_TREND_THRESHOLD, ADX_HYSTERESIS_CANDLES, VOLUME_SPIKE_FACTOR, VOLUME_CONFIRMATION_WINDOW) | PROFILE_ELIGIBLE_WITH_ADAPTER: переключаются СУЩЕСТВУЮЩИМ механизмом Stage A (3 исторических профиля), но вне Stage G |
| EXIT | 10 live-only (ATR-стоп-набор, TP=SL×2, BE/trail) | RUNTIME_ONLY: в движке потребителя нет (F-матрица: ATR-модель DIVERGENCE-DOCUMENTED, BE/trail NOT SUPPORTED) |
| RISK | 4 live-only (MAX_TRADES_PER_DAY, MAX_TOTAL_EXPOSURE, MAX_POSITION_SHARE, RISK_PER_TRADE) | RUNTIME_ONLY; 2 из них в движке NOT SUPPORTED |
| EXECUTION | 4 live-only (COMMISSION_MODE/PER_SIDE, SLIPPAGE_PERCENT, POSITION_QUANTITY_IS_LOTS) + модельные механики | RUNTIME_ONLY / не параметры |
| Прочее | calendar, identity-поля, screening/инфраструктура | ENGINE_ONLY / NOT_APPLICABLE |

При этом 2/2 параметров Exit движка, 2/2 переключаемых Stage D и 2/2
Execution движка + 7/7 run-setup — ПОКРЫТЫ.

### 2.3 Можно ли безопасно использовать Stage G для Stage H?

**ДА — для параметров симуляции, с монтажом тонкого адаптера.**
Механизм Stage G готов (fail-closed, атомарный, fingerprint-инвариант
resolved_config_hash == EngineConfig.config_sha256 — resolver.py:123–127;
паритет BASELINE доказан 46 тестами). КЛЮЧЕВАЯ ОГОВОРКА: в принятом
состоянии у strategy_profiles НЕТ ни одного production-вызова —
механизм вызывается только собственными тестами Stage G (grep по
candidate: callers только tests/test_stage_g_*.py). Stage H должен
добавить точку сборки прогона (см. 2.5) и точку выбора входной
конфигурации (Stage A-контур), а также данные (в G.1 загрузки
запрещены, данных нет).

### 2.4 Какой вариант интеграции рекомендуется?

**Вариант B — «Strategy Profile + отдельный adapter»**
(ARCHITECTURE_OPTIONS.md): сохранить Stage G/Stage A/Stage E
нетронутыми; новый слой композиции `research/` (ResearchRunSpec →
resolve_profile → to_engine_config + build_regression_config →
BacktestEngine + identity sidecar). Минимальная сложность, нулевой
риск регрессии для принятых этапов, полная обратная совместимость,
совместимость с Python 3.11.6, готовая точка входа Stage H.
Вариант A (расширить Stage G) отклонён: переписывает принятый Stage G,
меняет fingerprint-соглашения и упирается в контракт origin='regression_harness'
Stage A. Вариант C (единый профиль) — возможная будущая эволюция B,
сейчас избыточен (вход всё равно ограничен legacy-профилями).

### 2.5 Какие минимальные изменения понадобятся в будущем?

Только НОВЫЕ файлы (0 правок принятых): `research/__init__.py`,
`research/run_adapter.py` (композиция принятых API), 
`research/identity_sidecar.py` (canonical JSON sidecar),
3 файла тестов (паритет пути через адаптер / fail-closed / identity).
Детали — RECOMMENDED_ARCHITECTURE.md §3. Плюс процедурно: кураторские
профили реальных инструментов (регистрируются реестром Stage G без
правок кода) и источник данных Stage H.

### 2.6 Можно ли выполнить их без изменения Stage A–F?

**ДА (и без изменения Stage G).** Все необходимые API уже приняты и
публичны: strategy_profiles.resolve_profile / ResolvedProfile.to_engine_config /
identity_block (Stage G); LegacySamsungV4Strategy.build_regression_config
(Stage A, origin='regression_harness' корректен по построению);
BacktestEngine(strategy, strategy_config, engine_config, feed) + run_segments
(Stage E). Адаптер их только композиционирует.

### 2.7 Какие ограничения останутся?

1. Вход ограничен 3 принятыми legacy-профилями (SANDBOX_TEST /
   TECH_CHECK / CONSERVATIVE); новые значения входа = отдельный этап
   (принцип «не подбирать значения»).
2. calendar вне профилей (схема v1; решение Stage G).
3. Identity профиля в отчёте движка — хеш-основанная; человекочитаемая
   атрибуция — через sidecar; встраивание в формат отчёта Stage E —
   отдельное согласование.
4. Профиль переключает ПАРАМЕТРЫ, а не МОДЕЛЬ: момент исполнения,
   проскальзывание, стоп-геометрия, SL/TP-неоднозначность,
   частичные исполнения, дневные лимиты, портфельная экспозиция —
   фиксированные свойства принятой модели Stage E (F-матрица).
5. Успех профиля в движке НЕ означает готовность live-бота:
   live-контур (config.py) профилями не управляется; подключение —
   отдельный будущий проект.
6. Горячее переключение в движке невозможно по построению (компоненты
   принимают конфигурацию при создании) — переключение = новый прогон.

## 3. VERIFIED FACTS (каждое — ссылка на код)

1. Принятый Stage G = 21 чистое добавление поверх Stage F `7ab2b36…`
   (git diff: 0 модификаций).
2. Схема strategy_profile_v1 = ровно 13 параметров EngineConfig
   (models.py:59–80), валидация = пересечение правил Stage E + Stage D
   (validation.py:37–147), compatibility gate = ПРИНЯТЫЙ конструктор
   EngineConfig (resolver.py:104–113,143–163).
3. Fingerprint-инвариант: resolved_config_hash ==
   EngineConfig.config_sha256() при calendar=None (resolver.py:123–127;
   manifest.py:45–60; тест test_resolved_config_hash_equals_engine_config_sha).
4. Вход: StrategyRunner передаёт в EntrySignalInput ТОЛЬКО figi/ticker
   из EngineConfig (strategy_runner.py:233–239); все 14 входных
   параметров приходят из StrategyConfig.params, построенного Stage A
   адаптером (origin='regression_harness', fail-closed:
   strategies/legacy_samsung_v4/strategy.py:132–174,186–194); параметры
   применяются временной подменой атрибутов config с восстановлением
   в finally (_override_legacy_config :66–95).
5. strategy_profiles не вызывается никем, кроме собственных тестов
   Stage G (grep production-вызовов — пусто).
6. Exit-уровни фиксируются на входе позиции (execution.py:327–329);
   защитный оценщик проверяет breach по close (strategy_runner.py:139–156);
   стратегический выход = SELL-сигнал той же стратегии
   (SignalExitEvaluator :53–103) — Stage G на него не влияет.
7. Risk: RiskPolicy строится только из двух долей EngineConfig
   (risk_integration.py:67–73; strategy_risk.py:555–664); policy_hash
   фиксируется и перепроверяется (tamper-защита).
8. Execution: slippage adverse-only, ограничен свечой, раздельный учёт
   improvement (execution.py:82–220,248–260); комиссия rate×notional
   (:301); модель next-open (event_engine фазы 1a/1b/2/3).
9. Отчёт: metadata публикует engine_config_sha256, strategy_config_hash,
   risk_policy_hash, run_id, data_sha256 — но НЕ profile_id/profile_hash
   (report.py:155–184); identity-блок профиля существует как sidecar API
   (models.py:247–261).
10. Live-зона: параметры входа живут в config.py с активной веткой
    PROFILE="FORCE_TRADE" (config.py:76–87); риск-формула live с
    ATR-геометрией и фрикшном (risk_manager.py:104–143,233–259); BE/
    trail выключены (BE_TRAIL_ENABLED=False) и в движке отсутствуют.
11. Stage F-матрица (принятая): 14 EXACT / 3 PARTIAL / 4
    DIVERGENCE-DOCUMENTED / 4 NOT SUPPORTED / 2 N/A — границы
    применимости профилей к live-механикам.

## 4. ARCHITECTURAL RECOMMENDATIONS

1. Рекомендованный путь: Вариант B (адаптер) — RECOMMENDED_ARCHITECTURE.md
   (6 новых файлов, 0 правок принятых, fail-closed композиция).
2. Правило сравнения прогонов Stage H: сопоставимы только прогоны с
   одинаковыми data_sha256 + strategy_config_hash; профиль меняет
   ТОЛЬКО симуляционную часть.
3. Кураторские профили реальных инструментов — через register_profile
   без правок кода (механизм готов).
4. Не включать в профили параметры без потребителя (live-only лимиты,
   BE/trail, модельные механики) — граница фиксируется документацией.
5. Единый профиль (Вариант C) — рассматривать ТОЛЬКО при появлении
   второй стратегии/источника входных параметров.

## 5. UNVERIFIED / REQUIRES FUTURE TEST

1. Поведение адаптера (Вариант B) на реальных данных — не тестировалось
   (реализация запрещена на G.1; данных нет).
2. Качество (метрики) любых профилей с НЕ-baseline значениями — не
   оценивалось и не должно оцениваться до Stage H (запрет подбора).
3. Встраивание identity-блока в формат отчёта Stage E — требует
   отдельного согласования расширения принятого контракта.
4. Возможное расширение схемы v1 (entry-часть, calendar) — оценка
   дана, но любое расширение = новая версия схемы с новой приёмкой.
5. Поведение live-бота при гипотетическом подключении профилей —
   вне исследовательского контура, не оценивалось.

## 6. Проверки этапа (ТЗ §14) — краткий итог

* Stage A–F и Stage G не изменены: 196 файлов рабочей копии побайтно
  равны принятым блобам `bfe8f54…`; git diff F→G — только добавления
  (NO_CHANGES_STAGE_A_F_G_PROOF.txt — полные списки SHA-256).
* LIVE-операции: отсутствуют (только чтение файлов, git-операции read-only:
  fetch/log/diff/show, локальный worktree).
* Сетевые запросы: один git fetch исходного репозитория (фиксация
  версий по ТЗ §2); НИКАКИХ сетевых вызовов в коде не создавалось и
  не выполнялось; исторические данные не загружались.
* FORCE_TRADE: не использовался, не возвращался (встречается только как
  существующее значение config.py:76, зафиксированное как есть).
* Торговая логика: без изменений; тесты не запускались (запрещено
  менять исходники; read-only проверок достаточно — все утверждения
  основаны на чтении кода и принятых логах Stage G).

## 7. Состав поставки

| Файл | Содержание |
|---|---|
| README_STAGE_G1.md | этот файл — вердикты (ТЗ §15) |
| FULL_PARAMETER_INVENTORY.md | полная инвентаризация, 11 колонок, группы A–D + run-setup/identity/инфраструктура, классификация §6 |
| ENTRY_PARAMETER_AUDIT.md | глубокий аудит входа (ТЗ §6: «особенно внимательно ENTRY») |
| EXIT_RISK_EXECUTION_AUDIT.md | аудит Exit/Risk/Execution + различия модели |
| STAGE_G_TO_STAGE_E_FLOW.md | фактическая схема передачи конфигурации по переходам (ТЗ §7) |
| INTEGRATION_GAP_ANALYSIS.md | каталог пробелов G1–G8 с доказательствами |
| ARCHITECTURE_OPTIONS.md | варианты A/B/C и сравнение (ТЗ §9) |
| RECOMMENDED_ARCHITECTURE.md | рекомендованная архитектура (Вариант B) + план минимальных изменений |
| STAGE_H_READINESS.md | готовность к Stage H + целевой workflow (ТЗ §10–11) |
| NO_CHANGES_STAGE_A_F_G_PROOF.txt | SHA-256 доказательство неизменности Stage A–F/G |
| NO_LIVE_NO_NETWORK_PROOF.txt | доказательство отсутствия live/сети/FORCE_TRADE |
| SHA256_MANIFEST.txt | манифест поставки |

STATUS: **REVIEW COMPLETE** — аудит выполнен полностью, реализация не
проводилась, ни один принятый файл не изменён.

# SAMSUNG V4 — STAGE G.1 — FULL PARAMETER INVENTORY

Полная инвентаризация СУЩЕСТВУЮЩИХ параметров Samsung V4 с оценкой
охвата механизмом Stage G (strategy_profile_v1) и применимости в
историческом движке (Stage E/E.1). READ-ONLY аудит: ни один файл
исходников не изменялся; все ссылки на файл/строку проверены по
фактическому коду в состоянии принятого Stage G (commit `bfe8f54ee19c
69a94d5b126c9e166ee8e467a8fd`).

Источники (зафиксированы до работы, ТЗ G.1 §2):

| Источник | Фиксация |
|---|---|
| GitHub main HEAD (Samsung-V4-BASELINE) | `bfe8f54ee19c69a94d5b126c9e166ee8e467a8fd` (2026-11-29 12:33 +0300, «Add files via upload») — принятый Stage G |
| Принятый Stage F | `7ab2b360388535914a9e3206890860d67dd17fb8` (родительский коммит) |
| Diff `7ab2b36…` → `bfe8f54…` | 21 файл, ТОЛЬКО добавления (0 модификаций, 0 удалений) — проверено `git diff --name-status` |
| Stage E / E.1 | папки `Samsung_V4_STAGE_E/`, `Samsung_V4_STAGE_E1/` @ `bfe8f54…` |
| Stage D (strategy_risk.py) | `Samsung_V4_STAGE_D/candidate/strategy_risk.py` @ `bfe8f54…` |
| Исходный candidate (working bot) | `candidate/` @ `bfe8f54…` |
| MOEX Historical Lab | ТОЛЬКО контекст, не использовался |

Рабочая копия для чтения: локальный merge принятых снимков
(`work/stage_g_work/working_candidate`), верифицирован побайтно против
`bfe8f54…` (196 совпадений исходных файлов, 0 различий; см.
NO_CHANGES_STAGE_A_F_G_PROOF.txt).

## Метод колонок

| Колонка | Значение |
|---|---|
| Parameter ID | имя параметра в коде |
| Group | ENTRY / EXIT / RISK / EXECUTION / RUN SETUP / SCREENING / INFRASTRUCTURE / METADATA / IDENTITY |
| Source file | файл в принятом состоянии (для stage-снимков указана папка) |
| Source location | строки фактического кода |
| Current value | значение на `bfe8f54…`; «динамическое/вычисляемое» помечено |
| Type | тип значения |
| Units | единицы |
| Consumer | фактический потребитель (файл:строка вызова) |
| Stage G coverage | `INCLUDED` (в схеме strategy_profile_v1) / `NOT COVERED` |
| Historical applicability | `ENGINE-CONSUMED` (есть потребитель в движке) / `LIVE-ONLY` / `REGRESSION-HARNESS-ONLY` / `NONE` |
| Integration gap | что мешает включению в профиль / что потребуется (см. INTEGRATION_GAP_ANALYSIS.md, идентификаторы G1–G8) |

Классификация (ТЗ G.1 §6) приведена в итоговой сводке раздела 9;
каждой категории соответствует колонка Integration gap + причина.

## 1. GROUP A — ENTRY

Единственный КОНТРАКТНЫЙ источник параметров входа для исторического
движка — legacy-адаптер Stage A (`strategies/legacy_samsung_v4/`):
`params.json::shared_params` (базовые значения) + `profiles.py::PROFILES`
(исторические переопределения SANDBOX_TEST / TECH_CHECK / CONSERVATIVE),
спецификации — `schema.py::legacy_param_specs()` (14 параметров, строки
39–107). Потребитель — baseline `strategy.py::StrategyManager`, читающий
атрибуты модуля `config` В МОМЕНТ ВЫЗОВА (не при импорте); адаптер
временно устанавливает их через `_override_legacy_config`
(strategies/legacy_samsung_v4/strategy.py:66–95).

В live-боте те же имена читаются из `config.py`; на HEAD активна ветка
`PROFILE = "FORCE_TRADE"` (config.py:76), которая ПЕРЕОПРЕДЕЛЯЕТ 9 из
этих параметров (config.py:78–87).

### 1.1 Параметры входа legacy-адаптера (контракт Stage A, 14 шт.)

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| MA_FAST_PERIOD | ENTRY | strategies/legacy_samsung_v4/params.json | :6 (shared) | 9 | int | свечи | legacy strategy.py:261–263 (_ma_crossover_signal); live: config.py:64, ветка FORCE_TRADE config.py:82 (=2) → main.py:5260 | NOT COVERED | ENGINE-CONSUMED (через StrategyConfig.params → evaluate_entry) | G2: профиль не строит StrategyConfig; значения ограничены 3 принятыми историческими профилями (profiles.py) |
| MA_SLOW_PERIOD | ENTRY | params.json | :7 | 21 | int | свечи | legacy strategy.py:266–268; live: config.py:65, ветка :83 (=3) | NOT COVERED | ENGINE-CONSUMED | G2 (см. выше) |
| TREND_FILTER_MA_PERIOD | ENTRY | params.json | :8 | 100 | int | свечи | legacy strategy.py:231–236 (_trend_filter_ok); live: config.py:66, ветка :84 (=5) | NOT COVERED | ENGINE-CONSUMED | G2 |
| BB_PERIOD | ENTRY | params.json | :9 | 20 | int | свечи | legacy strategy.py:317,320–323 (_bb_rsi_signal); live: config.py:67 | NOT COVERED | ENGINE-CONSUMED | G2; в исторических профилях не переопределяется (только базовое значение) |
| BB_STD_DEV | ENTRY | params.json | :10 | 2 | float (spec) | STD | legacy strategy.py:323; live: config.py:68 | NOT COVERED | ENGINE-CONSUMED | G2 |
| RSI_PERIOD | ENTRY | params.json | :11 | 14 | int | свечи | legacy strategy.py:317,326–329; live: config.py:69 | NOT COVERED | ENGINE-CONSUMED | G2 |
| RSI_OVERBOUGHT | ENTRY | params.json | :12 | 70 | float (spec 0..100) | уровень RSI | legacy strategy.py:371; live: config.py:70, ветка :86 (=50) | NOT COVERED | ENGINE-CONSUMED | G2; инверсия порогов запрещена schema.py:137–143 (fail-closed) |
| RSI_OVERSOLD | ENTRY | params.json | :13 | 30 | float (spec 0..100) | уровень RSI | legacy strategy.py:355; live: config.py:71, ветка :85 (=50) | NOT COVERED | ENGINE-CONSUMED | G2 |
| MIN_CANDLES_FOR_SIGNAL | ENTRY | params.json | :14 | 60 | int | свечи | legacy strategy.py:32 (init), :197; live: config.py:72, ветка :87 (=10) → main.py:3299, main.py:5257 | NOT COVERED | ENGINE-CONSUMED | G2; T-17: соотношение с TREND_FILTER_MA_PERIOD сознательно не проверяется (schema.py:120–123) |
| ADX_PERIOD | ENTRY | params.json | :15 | 14 | int | свечи | legacy strategy.py:58,65,71 (get_market_regime); live: config.py:73 | NOT COVERED | ENGINE-CONSUMED | G2 |
| ADX_TREND_THRESHOLD | ENTRY | profiles.py:49–81 (в shared НЕ входит) | SANDBOX_TEST 15 / TECH_CHECK 20 / CONSERVATIVE 25 | по профилю | float (spec 0..100) | уровень ADX | legacy strategy.py:93; live: ТОЛЬКО ветки PROFILE (config.py:79/89/99/109; FORCE_TRADE=5) | NOT COVERED | ENGINE-CONSUMED (только через исторический профиль) | G2; параметр БЕЗ базового значения в params.json — существует только в legacy-профилях |
| ADX_HYSTERESIS_CANDLES | ENTRY | profiles.py | :50,60,70 (1 / 1 / 2) | по профилю | int (spec ≥1) | свечи | legacy strategy.py:84,87,147; live: ветки config.py:80/90/100/110 (FORCE_TRADE=1) | NOT COVERED | ENGINE-CONSUMED | G2; только в legacy-профилях (как ADX_TREND_THRESHOLD) |
| VOLUME_SPIKE_FACTOR | ENTRY | profiles.py | :52,62,72 (0.0 / 1.0 / 1.5) | по профилю | float (spec ≥0) | множитель объёма | legacy strategy.py:458 (_volume_confirmation); live: ветки config.py:81/91/101/111 (FORCE_TRADE=0.0) | NOT COVERED | ENGINE-CONSUMED | G2; 0.0 = подтверждение объёмом отключено (историческое значение SANDBOX_TEST/FORCE_TRADE) |
| VOLUME_CONFIRMATION_WINDOW | ENTRY | params.json | :16 | 20 | int | свечи | legacy strategy.py:439–441; live: config.py:121 | NOT COVERED | ENGINE-CONSUMED | G2 |

Дополнительно (НЕ параметры конфигурации, поведение вызова):

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| drop_incomplete (аргумент вызова) | ENTRY (data policy) | strategies/legacy_samsung_v4/strategy.py | :200 (проброс), strategy_runner.py:238 | False (движок) / True (live, main.py:5260) | bool | — | legacy strategy.py:412–425 | NOT COVERED | ENGINE-CONSUMED | НЕ параметр профиля: свойство канала данных (движок кормит только закрытые свечи); классификация NOT_APPLICABLE |
| (правила входа: пересечение MA, BB+RSI условия, гистерезис ADX, MA100-фильтр) | ENTRY (логика) | candidate/strategy.py | :288–306, :353–385, :81–170, :222–251 | зашито в коде | — | — | — | NOT COVERED | ENGINE-CONSUMED | НЕ параметр: изменение = изменение стратегии (запрещено); в профиль не включается никогда |

### 1.2 Live-ветка PROFILE (config.py) — параметры входа работающего бота

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| PROFILE | ENTRY (переключатель фильтров) | config.py | :76 | "FORCE_TRADE" | str | — | config.py:78–119 (ветвление) | NOT COVERED | LIVE-ONLY | G7: live-зона; механизм Stage G не изменяет config.py; FORCE_TRADE сознательно не переносится (Stage A/G) |
| ADX_TREND_THRESHOLD (ветка) | ENTRY | config.py | :79 | 5 | int | уровень ADX | strategy.py:93 | NOT COVERED | LIVE-ONLY | G7; NOT_SAFE_TO_SWITCH: значение принятого baseline |
| ADX_HYSTERESIS_CANDLES (ветка) | ENTRY | config.py | :80 | 1 | int | свечи | strategy.py:84,87,147 | NOT COVERED | LIVE-ONLY | G7 |
| VOLUME_SPIKE_FACTOR (ветка) | ENTRY | config.py | :81 | 0.0 | float | множитель | strategy.py:458 | NOT COVERED | LIVE-ONLY | G7 |
| MA_FAST_PERIOD (ветка) | ENTRY | config.py | :82 | 2 | int | свечи | strategy.py:261–263 | NOT COVERED | LIVE-ONLY | G7 |
| MA_SLOW_PERIOD (ветка) | ENTRY | config.py | :83 | 3 | int | свечи | strategy.py:266–268 | NOT COVERED | LIVE-ONLY | G7 |
| TREND_FILTER_MA_PERIOD (ветка) | ENTRY | config.py | :84 | 5 | int | свечи | strategy.py:231–236 | NOT COVERED | LIVE-ONLY | G7 |
| RSI_OVERSOLD (ветка) | ENTRY | config.py | :85 | 50 | int | уровень | strategy.py:355 | NOT COVERED | LIVE-ONLY | G7 |
| RSI_OVERBOUGHT (ветка) | ENTRY | config.py | :86 | 50 | int | уровень | strategy.py:371 | NOT COVERED | LIVE-ONLY | G7 |
| MIN_CANDLES_FOR_SIGNAL (ветка) | ENTRY | config.py | :87 | 10 | int | свечи | main.py:3299, main.py:5257 | NOT COVERED | LIVE-ONLY | G7 |
| Базовые MA_FAST/MA_SLOW/TREND_FILTER/BB_PERIOD/BB_STD_DEV/RSI_PERIOD/RSI_OVERBOUGHT/RSI_OVERSOLD/MIN_CANDLES/ADX_PERIOD | ENTRY | config.py | :64–73 | 9/21/100/20/2/14/70/30/60/14 | int | — | strategy.py (затенены веткой FORCE_TRADE для 9 ключей; ADX_PERIOD, BB_PERIOD, BB_STD_DEV, RSI_PERIOD всегда базовые) | NOT COVERED | LIVE-ONLY | G7; RUNTIME_ONLY: потребители в принятых live-модулях; переключение = правка config.py |

ИТОГО ENTRY: 14 контрактных параметров входа (legacy-адаптер) + ветка
PROFILE live (10 строк) + 2 не-параметра. В Stage G не входит НИ ОДИН
параметр входа (проверено: strategy_profiles/models.py:59–80 — в
ALL_PARAMETER_KEYS нет ни одного ENTRY-имени; validation.py:77–81
отклоняет неизвестные ключи fail-closed).

## 2. GROUP B — EXIT

Два контура выхода. Исторический движок: (a) защитные уровни
stop_price/take_price, фиксируемые НА ВХОДЕ из EngineConfig
(historical_engine/execution.py:327–329), контроль — protective
evaluator (strategy_runner.py:106–162) + внутрисвечная эмуляция
(event_engine.py:136–150); (b) стратегический выход = SELL-сигнал той
же стратегии (strategy_runner.py:53–103). Live-бот: ATR-стоп/TP=SL×2
(risk_manager.py:233–259) + опциональный безубыток/трейлинг (ВЫКЛЮЧЕН:
BE_TRAIL_ENABLED=False).

### 2.1 Historical engine (включены в Stage G)

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| stop_loss_fraction | EXIT | historical_engine/models.py (снимок Stage E1) | :409 (поле EngineConfig) | 0.02 (BASELINE) | float | доля входа | EngineConfig → execution.py:123 (стоп для Stage D), :327 (stop_price позиции), strategy_runner.py:139–148 (protective check), внутрисвечная защита | INCLUDED | ENGINE-CONSUMED | нет (паритет Stage G доказан; F-матрица 4.3: ФОРМУЛА уровней = DIVERGENCE-DOCUMENTED vs live ATR-стоп — различие МОДЕЛИ, не параметра) |
| take_profit_fraction | EXIT | historical_engine/models.py | :410 | None (TP ЯВНО отключён) | float/None | доля входа | execution.py:328–329 (take_price), strategy_runner.py:149–156 | INCLUDED | ENGINE-CONSUMED | нет; None = ЯВНОЕ отключение (validation.py:139–146) |

### 2.2 Live-only (нет потребителя в движке)

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| STOP_LOSS_PERCENT | EXIT | config.py | :34 | 0.012 | float | доля цены | risk_manager.py:124,238 (базовая дистанция стопа) | NOT COVERED | LIVE-ONLY | G6: в движке нет ATR-модели стопа (F-матрица 4.3 DIVERGENCE-DOCUMENTED); включение в профиль без потребителя запрещено (ТЗ G.1 §12) |
| MIN_STOP_LOSS_PERCENT | EXIT | config.py | :33 | 0.005 | float | доля цены | risk_manager.py:124,238 (max с базовым) | NOT COVERED | LIVE-ONLY | G6 |
| ATR_STOP_MULTIPLIER | EXIT | config.py | :36 | 1.5 | float | ×ATR | risk_manager.py:228 (volatility risk), :243 | NOT COVERED | LIVE-ONLY | G6 |
| ATR_PERIOD_INTRADAY | EXIT | config.py | :37 | 20 | int | свечи (5-мин) | risk_manager.py:215 (ATR серия) | NOT COVERED | LIVE-ONLY | G6 |
| MAX_ATR_STOP_PERCENT | EXIT | config.py | :39 | 0.03 | float | доля цены | risk_manager.py:130–132,241–243 (кэп ATR-стопа) | NOT COVERED | LIVE-ONLY | G6 |
| TAKE_PROFIT_RATIO | EXIT | config.py | :35 | 2.0 | float | ×стоп-дистанция | risk_manager.py:244 (TP = SL×2.0) | NOT COVERED | LIVE-ONLY | G6; семантика иная, чем take_profit_fraction (доля входа) — прямая подстановка НЕ эквивалентна |
| BE_TRAIL_ENABLED | EXIT | config.py | :50 | False | bool | — | main.py:413,1076,5137; execution.py:187,921–964 | NOT COVERED | LIVE-ONLY | G6; механика выключена; в движке NOT SUPPORTED (F-матрица) |
| BE_TRIGGER_R | EXIT | config.py | :51 | 1.0 | float | ×R | execution.py:935,958 (только при BE_TRAIL_ENABLED=True) | NOT COVERED | LIVE-ONLY | G6 |
| TRAIL_ATR_PERIOD | EXIT | config.py | :52 | 14 | int | свечи | main.py:1134 (только при BE_TRAIL_ENABLED=True) | NOT COVERED | LIVE-ONLY | G6 |
| TRAIL_ATR_MULTIPLIER | EXIT | config.py | :53 | 3.0 | float | ×ATR | execution.py:946,964 | NOT COVERED | LIVE-ONLY | G6 |

ИТОГО EXIT: 2/2 параметров движка покрыты Stage G; 10 live-параметров
не покрыты и НЕ имеют исторического потребителя.

## 3. GROUP C — RISK

Исторический движок: размер позиции СТРОГО через Stage D
(strategy_risk.py::calculate_position_size), политика RiskPolicy
строится RiskIntegration из EngineConfig
(historical_engine/risk_integration.py:67–73). У Stage D ровно ДВА
переключаемых параметра. Live-бот: RiskManager (risk_manager.py) со
своим набором лимитов.

### 3.1 Historical engine → Stage D (включены в Stage G)

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| risk_per_trade_fraction | RISK | historical_engine/models.py | :413 | 0.01 | float | доля капитала | risk_integration.py:70 → strategy_risk.py:603–606 (RiskPolicy), формула сайзинга Stage D | INCLUDED | ENGINE-CONSUMED | нет |
| max_position_notional_fraction | RISK | historical_engine/models.py | :414 | 0.5 | float | доля капитала (notional-кэп) | risk_integration.py:71–73 → strategy_risk.py:607–610 | INCLUDED | ENGINE-CONSUMED | нет |

### 3.2 Stage D — не-параметрические элементы политики (справочно)

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| RiskPolicy.strategy_id | IDENTITY | strategy_risk.py | :578 | из StrategyConfig ("legacy_samsung_v4") | str | — | привязка политики (ATTRIBUTION_MISMATCH при чужой конфигурации) | NOT COVERED | ENGINE-CONSUMED | НЕ параметр: идентичность; классификация NOT_APPLICABLE |
| RiskPolicy.config_hash | IDENTITY | strategy_risk.py | :579 | вычисляемый (Stage A.2) | str (SHA-256 hex) | — | verify_policy_hash при каждом расчёте (strategy_risk.py:633–652) | NOT COVERED | ENGINE-CONSUMED | вычисляемое значение; NOT_APPLICABLE |
| policy_hash | IDENTITY | strategy_risk.py | :479,619–622 | вычисляемый: hash(strategy_id, config_hash, risk, cap) | str | — | ledger.py:48,79,280,358 (по позиции) | NOT COVERED | ENGINE-CONSUMED | производный fingerprint; в профиль не включается |
| SizingInput.* (entry_price, protective_stop_price, available_equity, buying_power_limit, side…) | RISK (данные цикла) | strategy_risk.py | :678–…; заполнение risk_integration.py:134–146 | динамические | float/enum | — | calculate_position_size | NOT COVERED | ENGINE-CONSUMED | данные сделки, не конфигурация; NOT_APPLICABLE |

### 3.3 Live-only

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| RISK_PER_TRADE | RISK | config.py | :32 | 0.01 | float | доля капитала | risk_manager.py:104 (риск-бюджет) | NOT COVERED | LIVE-ONLY | G6/G7: движок использует risk_per_trade_fraction из EngineConfig (семантика совпадает — F-матрица 4.5 EXACT PARITY); live-константа — отдельная зона принятых модулей |
| MAX_POSITION_SHARE_PER_INSTRUMENT | RISK | config.py | :40 | 0.2 | float | доля капитала | risk_manager.py:142 (кэп стоимости позиции) | NOT COVERED | LIVE-ONLY | G6; движок: notional-кэп Stage D (0.5) — другой параметр; live-правило поверх не моделируется |
| MAX_TOTAL_EXPOSURE | RISK | config.py | :41 | 0.6 | float | доля портфеля | risk_manager.py:198–201 | NOT COVERED | LIVE-ONLY | G6 + G8: в движке NOT SUPPORTED (F-матрица 4.5: прогон = один инструмент, портфельной экспозиции нет); включение без потребителя запрещено |
| MAX_TRADES_PER_INSTRUMENT_PER_DAY | RISK | config.py | :42 | 5 | int | сделок/день | risk_manager.py:91 | NOT COVERED | LIVE-ONLY | G6 + G8: в движке NOT SUPPORTED (дневных счётчиков нет) |

ИТОГО RISK: 2/2 переключаемых параметров Stage D покрыты; 4 live-лимита
не покрыты; 2 из них не имеют исторического потребителя вообще
(NOT SUPPORTED по F-матрице).

## 4. GROUP D — EXECUTION

### 4.1 Historical engine (включены в Stage G)

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| commission_rate | EXECUTION | historical_engine/models.py | :407 | 0.001 | float | доля notional/сторона | execution.py:301 (entry_commission) и зеркально на выходах; risk_integration.py:125–126 (per-unit cost); ledger | INCLUDED | ENGINE-CONSUMED | нет (F-матрица 4.2: формула комиссии EXACT PARITY) |
| slippage_rate | EXECUTION | historical_engine/models.py | :408 | 0.0005 | float | доля цены/сторона | execution.py:252 (buy), :259 (sell) — adverse-only, ограничена диапазоном свечи | INCLUDED | ENGINE-CONSUMED | параметр покрыт; МОДЕЛЬ исполнения — DIVERGENCE-DOCUMENTED (см. 4.3) |

### 4.2 Live-only

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| COMMISSION_MODE | EXECUTION | config.py | :59 | "TRADER" | str | — | config.py:60 (выражение выбора тарифа, импорт-время) | NOT COVERED | LIVE-ONLY | G7; NOT_SAFE_TO_SWITCH: участвует в импорт-времени config.py |
| COMMISSION_PER_SIDE | EXECUTION | config.py | :60 | 0.0005 (TRADER) | float | доля notional/сторона | main.py:2470,2950 (модельная комиссия отчётности), risk_manager.py:125 (фрикшн сайзинга), execution.py:875 | NOT COVERED | LIVE-ONLY | G6/G7: движок берёт commission_rate из EngineConfig; live-константа — зона принятых модулей |
| SLIPPAGE_PERCENT | EXECUTION | config.py | :61 | 0.0002 | float | доля цены | risk_manager.py:125 (только ОЦЕНКА фрикшна сайзинга), execution.py:875; к реальным заявкам НЕ применяется (F-матрица 4.2) | NOT COVERED | LIVE-ONLY | G6/G7 |
| POSITION_QUANTITY_IS_LOTS | EXECUTION | config.py | :56 | True | bool | — | активного потребителя в коде нет (config-only) | NOT COVERED | LIVE-ONLY | NOT_APPLICABLE: нет активного потребителя |

### 4.3 Модельные механики исполнения (НЕ параметры — переключению профилем не подлежат)

| Элемент | Historical engine | Live V4 | Статус (F-матрица) |
|---|---|---|---|
| Момент исполнения | open(i+1) (execution.py:9–27; event_engine.py:97–134) | рыночный ордер сразу после сигнала | DIVERGENCE-DOCUMENTED |
| Проскальзывание | детерминированная adverse-only модель, ограничена свечой; раздельный учёт improvement (E.1 Correction 2, execution.py:82–220) | реальное рыночное | DIVERGENCE-DOCUMENTED |
| SL/TP в одной свече | консервативно: СТОП первым + AMBIGUITY_SL_TP_SAME_CANDLE | реальный внутрисвечный порядок (мониторинг 30-с) | DIVERGENCE-DOCUMENTED |
| Гэп через стоп | выход по open гэповой свечи, потеря = рыночный риск | обнаружение 30-с циклом, заявка по текущей цене | PARTIAL PARITY |
| Частичные исполнения | НЕ поддерживаются | поддерживаются (SDK) | NOT SUPPORTED |

Эти механики — принятый дизайн Stage E/E.1; их «переключение» профилем
означало бы изменение принятых этапов (ЗАПРЕЩЕНО). В профиль не
включаются (ТЗ G.1 §12: не включать параметры без реального
потребителя).

## 5. GROUP — RUN SETUP (включены в Stage G; обязательный контекст прогона)

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| figi | RUN SETUP | historical_engine/models.py | :404 | "TESTFIGI1" (TEST-ONLY идентичность принятого контура) | str | — | feed/ledger/report идентичность; EntrySignalInput (strategy_runner.py:234); SizingInput (risk_integration.py:136); проверка FIGI Stage D | INCLUDED | ENGINE-CONSUMED | G5: для реального исторического исследования (Stage H) потребуются реальные инструментальные значения — параметр профиль-eligible, значения заполняются кураторски |
| ticker | RUN SETUP | historical_engine/models.py | :405 | "TEST" | str | — | отчёт/диагностика (report.py:166) | INCLUDED | ENGINE-CONSUMED | G5 |
| initial_cash | RUN SETUP | historical_engine/models.py | :406 | 100000.0 | float | валюта портфеля | PortfolioLedger (engine.py:148–149), отчёт | INCLUDED | ENGINE-CONSUMED | нет |
| lot_size | RUN SETUP | historical_engine/models.py | :411 | 10 | int | акций/лот | Stage D floor до лота (risk_integration.py:142), Execution | INCLUDED | ENGINE-CONSUMED | G5: для реального инструмента — фактический лот |
| contract_multiplier | RUN SETUP | historical_engine/models.py | :412 | 1.0 | float | ×notional | Stage D/Execution (risk_integration.py:143, execution.py:299–310) | INCLUDED | ENGINE-CONSUMED | нет |
| expected_candle_interval_seconds | RUN SETUP (data policy) | historical_engine/models.py | :415 | None (контроль только хронологии) | int/None | секунд | HistoricalDataFeed; consistency gate (engine.py:45–104) | INCLUDED | ENGINE-CONSUMED | G5: при реальных исторических данных потребуется ЯВНОЕ значение интервала |
| gap_policy | RUN SETUP (data policy) | historical_engine/models.py | :416 | "REPORT" | str | — | HistoricalDataFeed (REPORT/STRICT) | INCLUDED | ENGINE-CONSUMED | нет |

## 6. GROUP — ENGINE-ONLY ПОЛИТИКИ ДАННЫХ (не в схеме v1)

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| calendar (TradingCalendar) | RUN SETUP (data policy) | historical_engine/models.py | :417 | None в канонической конфигурации | объект/None | — | календарная классификация пропусков (Stage E.1 Correction 1) | NOT COVERED | ENGINE-CONSUMED | G4: осознанно исключён из схемы v1 (объект с собственным SHA-256); расширение схемы — отдельное согласованное решение |
| PRICE_MAX_AGE_SECONDS | EXECUTION (data policy) | historical_engine/strategy_runner.py | :50 | None (проверка устаревания цены ОТКЛЮЧЕНА) | float/None | секунд | check_price (Stage C price gate, strategy_runner.py:285–291) | NOT COVERED | ENGINE-CONSUMED | константа модуля движка; фиксированное ЯВНОЕ решение Stage E; в профиль не включается |

## 7. GROUP — IDENTITY / ВЫБОР СТРАТЕГИИ / ПРОИЗВОДНЫЕ

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| ACTIVE_STRATEGY | METADATA (выбор стратегии) | engine_config.py (Stage A) | :64 (ENV_ACTIVE_STRATEGY), engine.json | null → UNCONFIGURED | str/null | — | fail-closed выбор СТРАТЕГИИ торгового режима (не параметров) | NOT COVERED | NONE (движок получает стратегию аргументом) | NOT_APPLICABLE: выбор стратегии ≠ выбор параметров; контуры не пересекаются (Stage G ARCHITECTURE_AUDIT.md §3.3) |
| strategy_id / strategy_version | IDENTITY | strategy_api.py | :747–… (StrategyConfig) | "legacy_samsung_v4" / "tsclp_v2.0" | str | — | атрибуция (attribution.py), RiskPolicy, отчёт | NOT COVERED | ENGINE-CONSUMED | НЕ параметр; NOT_APPLICABLE |
| config_hash (StrategyConfig) | IDENTITY | strategy_api.py; strategies/legacy_samsung_v4/strategy.py | compute_config_hash (:147–153 adapter) | вычисляемый (normalized params) | str | — | Stage D привязка, Entry/Exit решения, отчёт (report.py:171) | NOT COVERED | ENGINE-CONSUMED | производный; G3: именно он идентифицирует НАБОР ВХОДНЫХ параметров в отчёте — основа связки с будущим профилем |
| profile (имя legacy-профиля) | IDENTITY | strategies/legacy_samsung_v4/strategy.py | :155–158 (StrategyConfig.metadata["profile"]) | имя профиля ("SANDBOX_TEST"…) | str | — | Signal.metadata["profile"] (adapter :224–227) | NOT COVERED | REGRESSION-HARNESS-ONLY | G3: в EntryEvaluation.diagnostics НЕ копируется (strategy_contracts.py:867–872 — только signal_reason/direction/ticker); в отчёт движка не попадает |
| profile_id / profile_version / profile_hash / resolved_config_hash / activated_at_utc | IDENTITY | strategy_profiles/models.py | :247–261 (identity_block) | вычисляемые | str | — | sidecar-JSON (Stage G); в отчёт движка НЕ встроены | INCLUDED (identity-блок снимка) | ENGINE-CONSUMED (sidecar) | G3: report.py:155–184 содержит engine_config_sha256/strategy_config_hash/risk_policy_hash/run_id, но НЕ profile_*; связь — через инвариант resolved_config_hash == engine_config_sha256 (resolver.py:123–127) |
| run_id / data_sha256 / bundle_id | IDENTITY | historical_engine/report.py; data_feed.py; engine.py | :175–184 / :273–274 / :233–248 | вычисляемые | str | — | идентификация прогона | NOT COVERED | ENGINE-CONSUMED | производные; NOT_APPLICABLE |
| ENGINE_SCHEMA_VERSION | METADATA | engine.json | :6 | 1 | int | — | Stage A валидация | NOT COVERED | NONE | NOT_APPLICABLE |

## 8. GROUP — SCREENING / INFRASTRUCTURE / METADATA (live-only)

| Parameter ID | Group | Source file | Source location | Current value | Type | Units | Consumer | Stage G coverage | Historical applicability | Integration gap |
|---|---|---|---|---|---|---|---|---|---|---|
| TOP_VOLATILE_INSTRUMENTS_COUNT | SCREENING | config.py | :26 | 10 | int | инструментов | screener.py:197 | NOT COVERED | LIVE-ONLY | G7: скрининг — live-инфраструктура; в движке нет (данные задаёт фид) |
| VOLATILITY_PERIOD_DAYS | SCREENING | config.py | :27 | 30 | int | дней | screener.py:153,159 | NOT COVERED | LIVE-ONLY | G7 |
| VOLATILITY_REFRESH_HOURS | SCREENING | config.py | :28 | 24 | int | часов | screener.py:54 | NOT COVERED | LIVE-ONLY | G7 |
| MIN_DAILY_TURNOVER_RUB | SCREENING | config.py | :29 | 10_000_000 | int | RUB | screener.py:180 | NOT COVERED | LIVE-ONLY | G7 |
| ATR_PERIOD (дневной) | SCREENING | config.py | :38 | 14 | int | свечей (дневных) | screener.py:171 (ta.atr для скрина волатильности) | NOT COVERED | LIVE-ONLY | G7; НЕ путать с ATR_PERIOD_INTRADAY (риск-стоп) |
| USE_SANDBOX | INFRASTRUCTURE | config.py | :22 | True | bool | — | main.py, safe_start.py; validate(): False запрещён | NOT COVERED | LIVE-ONLY | NOT_APPLICABLE для профилей: режим безопасности |
| ENABLE_TELEGRAM | INFRASTRUCTURE | config.py | :23 | True | bool | — | main.py | NOT COVERED | LIVE-ONLY | NOT_APPLICABLE |
| API_RETRY_COUNT / API_RETRY_DELAY_SECONDS / API_REQUEST_TIMEOUT_SECONDS / API_CALL_DELAY_SECONDS | INFRASTRUCTURE | config.py | :124–127 | 3 / 5 / 10 / 0.03 | int/float | сек | tinkoff_client.py, screener.py | NOT COVERED | LIVE-ONLY | NOT_APPLICABLE: брокерская инфраструктура (в движке отсутствует) |
| TRADING_CYCLE_SECONDS / CANDLES_LOOKBACK_DAYS | INFRASTRUCTURE | config.py | :130–131 | 30 / 2 | int | сек / дней | main.py | NOT COVERED | LIVE-ONLY | NOT_APPLICABLE |
| RECONCILE_CONFIRM_MIN_AGE_SECONDS | INFRASTRUCTURE | config.py | :141 | 30 (= TRADING_CYCLE_SECONDS) | int | сек | main.py (getattr-fallback) | NOT COVERED | LIVE-ONLY | NOT_APPLICABLE |
| TINKOFF_API_TOKEN, TINKOFF_READONLY_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, TINKOFF_ACCOUNT_ID, TELEGRAM_ALLOWED_USER_ID, STARTING_BALANCE | INFRASTRUCTURE | config.py | :14–19,144 | из окружения | str | — | main.py, validate() | NOT COVERED | LIVE-ONLY | НЕ параметры стратегии: секреты/учётные данные; в профили не входят никогда |
| BUILD_VERSION | METADATA | config.py | :49 | "v2.3.2-stage1" | str | — | main.py getattr | NOT COVERED | LIVE-ONLY | NOT_APPLICABLE |

## 9. ИТОГОВАЯ КЛАССИФИКАЦИЯ (ТЗ G.1 §6)

| Категория | Параметры | Обоснование |
|---|---|---|
| PROFILE_ELIGIBLE (уже в профиле) | 13: stop_loss_fraction, take_profit_fraction, risk_per_trade_fraction, max_position_notional_fraction, commission_rate, slippage_rate, figi, ticker, initial_cash, lot_size, contract_multiplier, expected_candle_interval_seconds, gap_policy | Единственный контур, переключаемый без изменения Stage A–F; паритет BASELINE доказан тестами Stage G (PARITY_REPORT.md); полный resolved-снимок достижим |
| PROFILE_ELIGIBLE_WITH_ADAPTER | 14 параметров входа (таблица 1.1) | Потребители принимают параметры ТОЛЬКО через StrategyConfig.params (Stage A.2), который строится закрытым путём build_regression_config(profile_name) с origin='regression_harness' (adapter strategy.py:132–160; get_config отклоняет origin='engine' — strategy.py:162–174). Прямая инъекция в профиль = обход валидации Stage A. Нужен минимальный адаптер: профиль → ЯВНОЕ имя исторического профиля → ПРИНЯТЫЙ build_regression_config. Значения ограничены тремя принятыми профилями (новые значения = новая стратегия/новый этап) |
| ENGINE_ONLY | calendar, PRICE_MAX_AGE_SECONDS (§6); модельные механики исполнения (§4.3 — не параметры) | Существуют только в историческом движке; calendar — объект с собственным хешем, исключён из схемы v1 осознанно; механики — принятый дизайн Stage E/E.1, не параметры |
| RUNTIME_ONLY | Live-зона config.py с потребителями в main/strategy/risk_manager/execution/screener (таблицы 1.2, 2.2, 3.3, 4.2, 8: ~50 параметров) | Потребители — принятые live-модули; механизм Stage G не изменяет config.py (Stage G ARCHITECTURE_AUDIT.md §3.1); исторический движок их не читает |
| NOT_SAFE_TO_SWITCH | PROFILE="FORCE_TRADE" (config.py:76) и значения FORCE_TRADE-ветки (:78–87); COMMISSION_MODE (:59) | Изменение меняет поведение принятого baseline-бота / импорт-времени config.py; FORCE_TRADE сознательно не переносится ни Stage A, ни Stage G (ТЗ §1) |
| NOT_APPLICABLE | drop_incomplete, правила входа в коде, identity-поля (strategy_id, config_hash, policy_hash, run_id, data_sha256), SizingInput.*, ACTIVE_STRATEGY, ENGINE_SCHEMA_VERSION, USE_SANDBOX, ENABLE_TELEGRAM, API_*, TRADING_CYCLE_*, RECONCILE_*, секреты, BUILD_VERSION, POSITION_QUANTITY_IS_LOTS | Не являются переключаемыми параметрами стратегии: данные цикла, производные отпечатки, идентичность, инфраструктура |

Сводные числа:

* Параметров входа, не охваченных Stage G: **14 из 14** контрактных
  (все — PROFILE_ELIGIBLE_WITH_ADAPTER).
* EXIT: покрыты 2/2 параметров движка; live-only 10 — RUNTIME_ONLY.
* RISK: покрыты 2/2 переключаемых Stage D; live-only 4 — RUNTIME_ONLY
  (2 из них в движке NOT SUPPORTED).
* EXECUTION: покрыты 2/2 параметров движка; live-only 4 — RUNTIME_ONLY;
  модельные механики — не параметры.
* RUN SETUP: 7/7 покрыты.
* Вне профилей осознанно: calendar (ENGINE_ONLY), identity/производные
  (NOT_APPLICABLE), live-зона (RUNTIME_ONLY / NOT_SAFE_TO_SWITCH).

Проверка утверждений Stage G (PARAMETER_INVENTORY.md принятого Stage G):
состав 13 параметров схемы и состав исключений ПОДТВЕРЖДЕНЫ кодом;
уточнения настоящего документа — точные номера строк полей EngineConfig
(:404–417; инвентаризация Stage G ссылалась на строки docstring) и
явная категория PROFILE_ELIGIBLE_WITH_ADAPTER для входа.

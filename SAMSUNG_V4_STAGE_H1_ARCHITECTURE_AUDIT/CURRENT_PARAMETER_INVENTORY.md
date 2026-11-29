# SAMSUNG V4 — STAGE H.1 — CURRENT PARAMETER INVENTORY

Карта всех существующих параметров, которые могут относиться к стратегии.
READ-ONLY аудит: ни один файл исходников не изменялся. Все ссылки
«файл:строка» проверены по фактическому коду в принятом состоянии
(GitHub HEAD `674182f729aecfc9157900c69bf57ed9148d37b4` + принятый пакет
Stage G.2: `candidate/research/` + 4 исследовательских теста; полный
локальный tree принятого candidate — `301c66d2db0425546ada339494986c312d281a7b`,
см. NO_CHANGES_PROOF.txt).

## 0. Метод и модель контуров

Параметры Samsung V4 живут в ТРЁХ не пересекающихся контурах. Это ключевой
факт всей инвентаризации: «параметр стратегии» — не одно множество, а три,
с разными механизмами чтения, валидации и хеширования.

| Контур | Источник значений | Механизм чтения | Хеш идентичности | Кто потребляет |
|---|---|---|---|---|
| **LIVE** — работающий бот (baseline, Tsclp_v2.1_volatile) | `config.py` (модульные константы + ветвление `PROFILE`) | прямое чтение атрибутов модуля `config` в момент вызова | нет (config.py не хешируется) | `main.py`, `strategy.py`, `risk_manager.py`, `execution.py`, `screener.py` |
| **ENTRY (Stage A)** — контракт входа исторического движка | `strategies/legacy_samsung_v4/params.json` (11 shared) + `profiles.py::PROFILES` (3 исторических профиля) | `build_regression_config(profile)` → временная установка атрибутов `config` через `_override_legacy_config` → оригинальный `StrategyManager` | `StrategyConfig.config_hash` (SHA-256 канонического JSON параметров) | `historical_engine/strategy_runner.py` → `LegacySamsungV4Strategy.evaluate_entry` |
| **SIM (Stage G)** — параметры симуляции исторического движка | `strategy_profiles` (реестр, схема `strategy_profile_v1`, 13 ключей) | `resolve_profile(id)` → `ResolvedProfile.to_engine_config()` → `EngineConfig` | `profile_hash`, `resolved_config_hash` == `EngineConfig.config_sha256()` | `historical_engine` (исполнение/риск/издержки/run-setup) |

Правило чтения колонок: «файл:строки» — фактическое место определения
значения/спецификации; «читается в» — фактические потребители, проверенные
grep-сканом и чтением кода. Классификация применимости:

* `USER-CONFIG` — параметр типизирован и валидируется принятым контрактом;
  безопасно передавать через пользовательскую конфигурацию будущей системы;
* `ADAPTER-ONLY` — параметр доступен движку только через принятый
  промежуточный путь (исторические профили Stage A / реестр Stage G);
  прямая инъекция обходит валидацию — запрещена;
* `RUNTIME-ONLY` — потребители только в принятых live-модулях бота;
  механизм пользовательских стратегий их не затрагивает;
* `NOT-SAFE` — изменение меняет поведение принятого baseline / импорт-время
  `config.py`; пользовательской конфигурации не подлежит;
* `ENGINE-ONLY` — существует только в историческом движке, вне схемы
  пользовательских параметров (решение принятых этапов);
* `N/A` — не является переключаемым параметром стратегии (идентичность,
  производные хеши, данные цикла, секреты, инфраструктура).

---

## 1. Индикаторы

### 1.1. Параметры индикаторов контура ENTRY (Stage A, 14 контрактных)

Единственный контрактный источник параметров входа для исторического
движка — `strategies/legacy_samsung_v4/schema.py::legacy_param_specs()`
(строки 39–107). Значения: `params.json::shared_params` + переопределения
`profiles.py::PROFILES`. Потребитель — baseline `strategy.py::StrategyManager`.

| Параметр | Расположение (значения) | Спецификация | Текущее значение | Тип/формат | Читается в | Зависимые компоненты | Класс |
|---|---|---|---|---|---|---|---|
| `MA_FAST_PERIOD` | params.json:6; profiles.py:53/:64/:75 (SANDBOX_TEST=5, TECH_CHECK=9, CONSERVATIVE=9); live config.py:64 | schema.py:48-51 (int ≥1) | 9 (shared) | int, свечи | strategy.py:261-263 (`_ma_crossover_signal`); live: strategy.py:261 → main.py:5260 | правило пересечения MA; config_hash | USER-CONFIG (ADAPTER-ONLY для значений: только 3 профиля) |
| `MA_SLOW_PERIOD` | params.json:7; profiles.py:54/:65/:76 (13/21/21); live config.py:65 | schema.py:52-55 (int ≥1) | 21 | int, свечи | strategy.py:266-268 | то же | USER-CONFIG (ADAPTER-ONLY) |
| `TREND_FILTER_MA_PERIOD` | params.json:8; profiles.py:55/:66/:77 (50/100/100); live config.py:66 | schema.py:56-59 (int ≥1) | 100 | int, свечи | strategy.py:231-236 (`_trend_filter_ok`) | фильтр MA100; блокирует BUY/SELL | USER-CONFIG (ADAPTER-ONLY) |
| `BB_PERIOD` | params.json:9; live config.py:67 (в legacy-профилях НЕ переопределяется) | schema.py:60-63 (int ≥1) | 20 | int, свечи | strategy.py:317,320-323 (`_bb_rsi_signal`) | ветка RANGE | USER-CONFIG (ADAPTER-ONLY) |
| `BB_STD_DEV` | params.json:10; live config.py:68 | schema.py:64-67 (float >0) | 2 | float, множитель СКО | strategy.py:323 | ветка RANGE | USER-CONFIG (ADAPTER-ONLY) |
| `RSI_PERIOD` | params.json:11; live config.py:69 | schema.py:68-71 (int ≥1) | 14 | int, свечи | strategy.py:317,326-329 | ветка RANGE | USER-CONFIG (ADAPTER-ONLY) |
| `RSI_OVERSOLD` | params.json:13; profiles.py:56/:67/:78 (40/30/30); live config.py:71 | schema.py:72-76 (float 0..100) | 30 | float, уровень RSI | strategy.py:355 (BUY: `last_close < lower and rsi < OVERSOLD`) | BUY-условие RANGE; инверсия с OVERBOUGHT запрещена schema.py:137-143 | USER-CONFIG (ADAPTER-ONLY) |
| `RSI_OVERBOUGHT` | params.json:12; profiles.py:57/:68/:79 (60/70/70); live config.py:70 | schema.py:77-80 (float 0..100) | 70 | float, уровень RSI | strategy.py:371 (SELL: `last_close > upper and rsi > OVERBOUGHT`) | SELL-условие RANGE | USER-CONFIG (ADAPTER-ONLY) |
| `MIN_CANDLES_FOR_SIGNAL` | params.json:14; profiles.py:58/:69/:80 (60/60/60); live config.py:72 | schema.py:81-85 (int ≥1) | 60 | int, свечи | strategy.py:32 (`__init__`), :197 (`get_signal`); live: main.py:3299, :5257 | готовность данных (HOLD при недостатке); НЕ ограничение конфигурации (T-17, schema.py:120-123) | USER-CONFIG (ADAPTER-ONLY) |
| `ADX_PERIOD` | params.json:15; live config.py:73 | schema.py:86-89 (int ≥1) | 14 | int, свечи | strategy.py:58,65,71 (`get_market_regime`) | определение режима TREND/RANGE | USER-CONFIG (ADAPTER-ONLY) |
| `ADX_TREND_THRESHOLD` | ТОЛЬКО в legacy-профилях: profiles.py:50/:61/:72 (15/20/25); live: ветки config.py:79/89/99/109 (FORCE_TRADE=5) — базового значения в params.json НЕТ | schema.py:90-93 (float 0..100) | 25 (CONSERVATIVE) | float, уровень ADX | strategy.py:92-95 (`above = all(value > threshold)`) | граница TREND/RANGE | USER-CONFIG (ADAPTER-ONLY) |
| `ADX_HYSTERESIS_CANDLES` | profiles.py:51/:62/:73 (1/1/2); live: ветки config.py:80/90/100/110 | schema.py:94-97 (int ≥1) | 2 (CONSERVATIVE) | int, свечи | strategy.py:84-85 (окно ADX-хвоста), :147-158 (число подтверждений) | гистерезис режима; двойное использование окна и подтверждений — принятая семантика (ADX_HYSTERESIS_AUDIT.md G.2 §1) | USER-CONFIG (ADAPTER-ONLY) |
| `VOLUME_SPIKE_FACTOR` | profiles.py:52/:63/:74 (0.0/1.0/1.5); live: ветки config.py:81/91/101/111 | schema.py:98-102 (float ≥0; 0.0 отключает проверку) | 1.5 (CONSERVATIVE) | float, множитель объёма | strategy.py:458 (`_volume_confirmation`: `last >= avg * factor`) | подтверждение объёмом BUY/SELL | USER-CONFIG (ADAPTER-ONLY) |
| `VOLUME_CONFIRMATION_WINDOW` | params.json:16; live config.py:121 | schema.py:103-106 (int ≥1) | 20 | int, свечи | strategy.py:439-441 (окно усреднения) | подтверждение объёмом | USER-CONFIG (ADAPTER-ONLY) |

### 1.2. Индикаторы, существующие ТОЛЬКО в live-зоне

| Параметр | Расположение | Текущее значение | Тип | Читается в | Назначение | Класс |
|---|---|---|---|---|---|---|
| `ATR_PERIOD_INTRADAY` | config.py:37 | 20 | int, свечи (5-минутные) | risk_manager.py:215 (`_calculate_volatility_risk`) | ATR-стоп live-бота | RUNTIME-ONLY |
| `ATR_STOP_MULTIPLIER` | config.py:36 | 1.5 | float ×ATR | risk_manager.py:228, :243 | дистанция ATR-стопа live | RUNTIME-ONLY |
| `TRAIL_ATR_PERIOD` | config.py:52 | 14 | int, свечи | main.py:1134, execution.py:946, :964 | ATR трейлинга (только при `BE_TRAIL_ENABLED=True`) | RUNTIME-ONLY |
| `ATR_PERIOD` (дневной) | config.py:38 | 14 | int, дневные свечи | screener.py:171 (`ta.atr`) | скрининг волатильности; НЕ путать с `ATR_PERIOD_INTRADAY` | RUNTIME-ONLY |

**Индикаторы, которых НЕТ в исходниках** (фиксация отсутствия, не домысел):
EMA, MACD, Stochastic, скользящие средние объёма как самостоятельный
индикатор, спред-индикатор. Используются ровно: SMA (pandas_ta `ta.sma`),
Bollinger Bands (`ta.bbands`), RSI (`ta.rsi`), ADX (`ta.adx`), ATR
(`ta.atr` — только live-риск/скрининг, в движке ATR отсутствует).

---

## 2. Условия входа

**Важно: сами условия — КОД, а не параметры.** Ниже перечислены правила,
зашитые в принятых файлах, и их параметрические «ручки» (см. §1).

| Условие | Расположение | Семантика | Параметрические ручки | Класс |
|---|---|---|---|---|
| Режим рынка TREND/RANGE с гистерезисом ADX | strategy.py:45-170 (`get_market_regime`) | все последние HYS значений ADX > порога → TREND; смена режима только после HYS последовательных НОВЫХ свечей; первый режим — немедленно; повторный вызов на той же свече не увеличивает счётчик | ADX_PERIOD, ADX_TREND_THRESHOLD, ADX_HYSTERESIS_CANDLES | условие = КОД (изменять запрещено); параметры USER-CONFIG (ADAPTER-ONLY) |
| Пересечение MA (TREND) | strategy.py:253-310 (`_ma_crossover_signal`) | prev: fast<slow, last: fast>slow → BUY; зеркально → SELL | MA_FAST_PERIOD, MA_SLOW_PERIOD, TREND_FILTER_MA_PERIOD (фильтр) | КОД + параметры |
| BB+RSI реверс (RANGE) | strategy.py:312-389 (`_bb_rsi_signal`) | close < нижняя полоса И RSI < OVERSOLD → BUY; close > верхняя И RSI > OVERBOUGHT → SELL | BB_PERIOD, BB_STD_DEV, RSI_PERIOD, RSI_OVERSOLD, RSI_OVERBOUGHT | КОД + параметры |
| Фильтр тренда MA100 | strategy.py:222-251 (`_trend_filter_ok`) | BUY запрещён, если close < MA100; SELL запрещён, если close > MA100; недостаток данных → запрет | TREND_FILTER_MA_PERIOD | КОД + параметр |
| Подтверждение объёмом | strategy.py:429-465 (`_volume_confirmation`) | объём последней свечи ≥ среднее окно-1 × фактор | VOLUME_SPIKE_FACTOR (0.0 = выкл.), VOLUME_CONFIRMATION_WINDOW | КОД + параметры |
| Готовность данных | strategy.py:197-198 | len(prepared) < MIN_CANDLES_FOR_SIGNAL → HOLD | MIN_CANDLES_FOR_SIGNAL | КОД + параметр |
| drop_incomplete (политика свечи) | strategy.py:391-427; движок: strategy_runner.py:238 (`False`), live main.py:5260 (`True`) | удалять последнюю незакрытую свечу только при явном False-флаге | не параметр конфигурации — свойство канала данных | N/A |

Пробоев (breakout-логики), подтверждений несколькими индикаторами сверх
перечисленного, дополнительных пользовательских фильтров входа в исходниках
НЕТ. Комбинация «режим → правило» (TREND→MA-кросс, RANGE→BB+RSI) —
зашитая структура strategy.py:204-208.

---

## 3. Условия выхода

Два контура выхода с РАЗНОЙ семантикой (расхождение моделей зафиксировано
Stage F, F-матрица 4.3 — DIVERGENCE-DOCUMENTED).

### 3.1. Исторический движок (Stage E/D/C)

| Параметр/механика | Расположение | Текущее значение | Тип/формат | Читается в | Семантика | Класс |
|---|---|---|---|---|---|---|
| `stop_loss_fraction` | historical_engine/models.py:409 (обязательное поле EngineConfig); значения — Stage G profiles/registry.py:43 | 0.02 (BASELINE) | float (0;1] | execution.py:327 (`stop_price = exec_price * (1 - frac)`), strategy_runner.py:139-148 (protective), event_engine.py:136-150 (внутрисвечная защита) | защитный стоп НИЖЕ входа на долю; обязателен (без него Stage D блокирует вход MISSING_REQUIRED_DATA) | USER-CONFIG (через Stage G профиль) |
| `take_profit_fraction` | historical_engine/models.py:410; registry.py:44 (BASELINE=None) | None (TP ЯВНО отключён) | float (0;1] или None | execution.py:328-329, strategy_runner.py:149-156 | цель ВЫШЕ входа на долю; None = осознанное отключение (validation.py:139-146) | USER-CONFIG (через Stage G профиль) |
| Стратегический выход по сигналу | strategy_runner.py:53-103 (`SignalExitEvaluator`) | SELL-сигнал → STRATEGIC_EXIT | механика Stage C | контракт Stage C merge | BUY/HOLD → NO_EXIT; SELL → выход; код причины STRATEGIC_EXIT_SELL_SIGNAL | КОД движка; сигнал даёт стратегия (для legacy — та же логика входа) |
| Защитный выход (SL/TP-уровни) | strategy_runner.py:106-162 (`StopLevelsProtectiveEvaluator`); levels_provider engine.py:153-158 | уровни из OpenPosition | механика движка | strategy_contracts.py (merge) | SL ниже входа / TP выше; гэп через стоп → выход по open (execution model) | КОД движка, не параметр |
| Порядок SL/TP в одной свече | event_engine.py:12-14, execution (модель) | консервативно: СТОП первым + флаг AMBIGUITY_SL_TP_SAME_CANDLE | не параметр | отчёт (ambiguity_incidents) | принятый дизайн Stage E | ENGINE-ONLY |

### 3.2. Live-зона (бот) — не имеют потребителя в движке

| Параметр | Расположение | Текущее значение | Тип | Читается в | Семантика | Класс |
|---|---|---|---|---|---|---|
| `STOP_LOSS_PERCENT` | config.py:34 | 0.012 | float, доля цены | risk_manager.py:124, :238 | базовая дистанция стопа live | RUNTIME-ONLY |
| `MIN_STOP_LOSS_PERCENT` | config.py:33 | 0.005 | float, доля | risk_manager.py:124, :238 (max с базовым) | нижняя граница стопа | RUNTIME-ONLY |
| `TAKE_PROFIT_RATIO` | config.py:35 | 2.0 | float ×стоп-дистанция | risk_manager.py:244 (`tp = sl_dist * 2.0`) | TP = стоп-дистанция × 2. **НЕ эквивалентно** `take_profit_fraction` (доля входа) — прямая подстановка запрещена | RUNTIME-ONLY |
| `MAX_ATR_STOP_PERCENT` | config.py:39 | 0.03 | float, доля цены | risk_manager.py:130-132, :241-243 | кэп ATR-стопа | RUNTIME-ONLY |
| `BE_TRAIL_ENABLED` | config.py:50 | False (механика ВЫКЛЮЧЕНА) | bool | main.py:413, :1076, :5137; execution.py:187, :921-964 | безубыток/трейлинг (ступень 1, v2.3.0-stage1) | RUNTIME-ONLY |
| `BE_TRIGGER_R` | config.py:51 | 1.0 | float ×R | execution.py:935, :958 | порог перевода в безубыток (r_peak по mfe_price) | RUNTIME-ONLY |
| `TRAIL_ATR_MULTIPLIER` | config.py:53 | 3.0 | float ×ATR | execution.py:946, :964 | дистанция трейлинга: SL = mfe − 3×ATR | RUNTIME-ONLY |

**Выходов, которых НЕТ в исходниках** (фиксация отсутствия): перенос стопа
в движке (трейлинг) — только live и выключен; частичная фиксация — НЕТ
нигде; выход по времени — НЕТ нигде; выход по внешнему событию — НЕТ.

---

## 4. Фильтры

| Параметр/механика | Расположение | Текущее значение | Тип | Читается в | Семантика | Класс |
|---|---|---|---|---|---|---|
| Скрининг волатильности (топ инструментов) | `TOP_VOLATILE_INSTRUMENTS_COUNT` config.py:26 | 10 | int | screener.py:197 | количество инструментов в рабочем наборе | RUNTIME-ONLY |
| `VOLATILITY_PERIOD_DAYS` | config.py:27 | 30 | int, дней | screener.py:153, :159 | окно волатильности скрининга | RUNTIME-ONLY |
| `VOLATILITY_REFRESH_HOURS` | config.py:28 | 24 | int, часов | screener.py:54 | период пересчёта скрининга | RUNTIME-ONLY |
| `MIN_DAILY_TURNOVER_RUB` | config.py:29 | 10_000_000 | int, RUB | screener.py:180 | фильтр ликвидности (дневной оборот) | RUNTIME-ONLY |
| `MIN_CANDLES_FOR_SIGNAL` | (см. §1.1) | 60 | int | strategy.py:32, :197 | фильтр готовности данных (не ограничение конфигурации, T-17) | USER-CONFIG (ADAPTER-ONLY) |
| Подтверждение объёмом | (см. §1.1 `VOLUME_SPIKE_FACTOR`) | 1.5 | float | strategy.py:458 | фильтр объёма на сигнале | USER-CONFIG (ADAPTER-ONLY) |
| Время формирования свечи | strategy.py:412-425 (`is_complete`); фид: data_feed.py (только закрытые свечи) | движок кормит только закрытые; live — drop_incomplete=True | политика данных | strategy.py:414-425, strategy_runner.py:238 | фильтр незакрытых свечей | N/A (свойство канала) |
| Фильтр спреда | — | **ОТСУТСТВУЕТ** | — | — | в исходниках спред-фильтра нет | фиксация отсутствия |
| Фильтр волатильности на входе | — | **ОТСУТСТВУЕТ** (косвенно — режим ADX) | — | — | отдельного фильтра волатильности на сигнале нет | фиксация отсутствия |

---

## 5. Управление риском

### 5.1. Исторический движок → Stage D (полный и единственный риск-контур движка)

| Параметр | Расположение | Текущее значение | Тип/формат | Читается в | Семантика | Класс |
|---|---|---|---|---|---|---|
| `risk_per_trade_fraction` | historical_engine/models.py:413; Stage G registry.py:46 (BASELINE 0.01) | 0.01 | float (0;1] | risk_integration.py:67-73 → strategy_risk.py:603-606 (RiskPolicy); формула сайзинга strategy_risk.py:1390+ | риск-бюджет сделки как доля капитала | USER-CONFIG (через Stage G профиль) |
| `max_position_notional_fraction` | historical_engine/models.py:414; registry.py:47 (0.5) | 0.5 | float (0;1] | risk_integration.py:67-73 → strategy_risk.py:607-610 | notional-кэп одной позиции | USER-CONFIG (через Stage G профиль) |

Не-параметрические элементы Stage D (справочно): `RiskPolicy.strategy_id` /
`config_hash` / `policy_hash` (strategy_risk.py:578-579, :619-622) —
жёсткая привязка политики к конфигурации; расхождение →
ATTRIBUTION_MISMATCH/CONFIG_HASH_MISMATCH (fail-closed);
`verify_policy_hash` (:633-652) — tamper-защита. Направление: только LONG
(`SUPPORTED_TRADE_SIDES = (TradeSide.LONG,)`, strategy_risk.py:463);
SHORT → REASON_SIDE_UNSUPPORTED_SHORT (:227).

### 5.2. Live-зона (бот)

| Параметр | Расположение | Текущее значение | Тип | Читается в | Семантика | Класс |
|---|---|---|---|---|---|---|
| `RISK_PER_TRADE` | config.py:32 | 0.01 | float, доля | risk_manager.py:104 | риск-бюджет сделки live | RUNTIME-ONLY |
| `MAX_POSITION_SHARE_PER_INSTRUMENT` | config.py:40 | 0.2 | float, доля капитала | risk_manager.py:142 | кэп стоимости позиции (отличается от движка: 0.2 vs notional-кэп Stage D 0.5 — разные параметры, не эквивалентны) | RUNTIME-ONLY |
| `MAX_TOTAL_EXPOSURE` | config.py:41 | 0.6 | float, доля портфеля | risk_manager.py:198-201 | портфельная экспозиция; в движке НЕ моделируется (F-матрица 4.5 NOT SUPPORTED) | RUNTIME-ONLY |
| `MAX_TRADES_PER_INSTRUMENT_PER_DAY` | config.py:42 | 5 | int, сделок/день | risk_manager.py:91 | дневной лимит сделок; в движке НЕ моделируется | RUNTIME-ONLY |

---

## 6. Исполнение и издержки

| Параметр | Контур | Расположение | Текущее значение | Тип | Читается в | Класс |
|---|---|---|---|---|---|---|
| `commission_rate` | движок | historical_engine/models.py:407; Stage G registry.py:49 (0.001) | 0.001 | float [0;1) | execution.py:301 (комиссия входа) и зеркально выходов; risk_integration.py:125-126 | USER-CONFIG (Stage G профиль); F-матрица 4.2 — формула EXACT PARITY с live |
| `slippage_rate` | движок | historical_engine/models.py:408; registry.py:50 (0.0005) | 0.0005 | float [0;1) | execution.py:252 (buy), :259 (sell) — adverse-only, ограничена диапазоном свечи | USER-CONFIG (Stage G профиль); МОДЕЛЬ исполнения — DIVERGENCE-DOCUMENTED |
| `COMMISSION_MODE` | live | config.py:59 | "TRADER" | str | config.py:60 (выбор тарифа В МОМЕНТ ИМПОРТА) | NOT-SAFE (импорт-время) |
| `COMMISSION_PER_SIDE` | live | config.py:60 | 0.0005 (TRADER) | float | main.py:2470, :2950; risk_manager.py:125; execution.py:875 | RUNTIME-ONLY |
| `SLIPPAGE_PERCENT` | live | config.py:61 | 0.0002 | float | risk_manager.py:125 (оценка фрикшна сайзинга), execution.py:875; к реальным заявкам НЕ применяется | RUNTIME-ONLY |
| `POSITION_QUANTITY_IS_LOTS` | live | config.py:56 | True | bool | активного потребителя нет (config-only) | N/A |

Модельные механики исполнения (НЕ параметры, переключению не подлежат —
принятый дизайн Stage E/E.1): момент исполнения open(i+1) (event_engine.py:7-18);
адверсное проскальзывание с раздельным учётом improvement (E.1 Correction 2);
гэп-стоп → SL → TP; частичные исполнения НЕ поддерживаются.

---

## 7. Run-setup движка (обязательный контекст прогона)

| Параметр | Расположение | Текущее значение (BASELINE) | Тип/формат | Читается в | Класс |
|---|---|---|---|---|---|
| `figi` | historical_engine/models.py:404 | "TESTFIGI1" (TEST-ONLY) | непустая строка | фид/ledger/report; EntrySignalInput (strategy_runner.py:234); Stage D проверка FIGI | USER-CONFIG (Stage G профиль; для реальных данных — кураторские значения, пробел G5 G.1) |
| `ticker` | models.py:405 | "TEST" | непустая строка | report.py:166 | USER-CONFIG (Stage G) |
| `initial_cash` | models.py:406 | 100000.0 | число > 0 | engine.py:148-149 (PortfolioLedger) | USER-CONFIG (Stage G) |
| `lot_size` | models.py:411 | 10 | int > 0 | Stage D floor до лота (risk_integration.py:142) | USER-CONFIG (Stage G) |
| `contract_multiplier` | models.py:412 | 1.0 | число > 0 | risk_integration.py:143, execution.py:299-310 | USER-CONFIG (Stage G) |
| `expected_candle_interval_seconds` | models.py:415 | None (только контроль хронологии) | int > 0 или None | data_feed.py:91 (контроль гэпов), engine.py:70-75 (consistency gate) | USER-CONFIG (Stage G); при реальных данных — ЯВНОЕ значение |
| `gap_policy` | models.py:416 | "REPORT" | "REPORT"/"STRICT" | data_feed.py:123, :146 | USER-CONFIG (Stage G) |
| `calendar` (TradingCalendar) | models.py:417 | None в канонической конфигурации | объект с calendar_sha256 (включает часовой пояс) | data_feed.py:92 (календарная классификация гэпов), engine.py:81-95 (consistency) | ENGINE-ONLY (осознанно вне схемы Stage G v1 — пробел G4 G.1); в G.2 передаётся через фид (calendar_mode PRESENT/ABSENT, run_adapter.py:290-314) |
| `PRICE_MAX_AGE_SECONDS` | strategy_runner.py:50 | None (проверка устаревания цены отключена) | float/None | strategy_runner.py:285-291 (price gate Stage C) | ENGINE-ONLY (константа движка) |

---

## 8. Идентичность, выбор стратегии, производные значения (не параметры)

| Элемент | Расположение | Значение/семантика | Класс |
|---|---|---|---|
| `ACTIVE_STRATEGY` | engine.json:7 (null); engine_config.py:64, :117-287 | выбор СТРАТЕГИИ торгового режима (env > JSON); null → UNCONFIGURED (торговля запрещена); неизвестное — CONFIG_ERROR; на текущем HEAD activatable_strategy_ids() пуст → ЛЮБОЕ значение даёт CONFIG_ERROR (engine_config.py:35-36) | механизм выбора стратегии, не параметр стратегии |
| `ENGINE_SCHEMA_VERSION` | engine.json:6 | 1 | N/A |
| `strategy_id` / `strategy_version` | strategy_api.py:953-954; legacy: strategies/legacy_samsung_v4/strategy.py:61-63 | "legacy_samsung_v4" / "tsclp_v2.0" | идентичность |
| `config_hash` (StrategyConfig) | strategy_api.py:502-553 | SHA-256 канонического JSON {config_hash_version, hash_algorithm, strategy_id, strategy_version, params}; секреты/время/пути не участвуют | производный fingerprint НАБОРА ПАРАМЕТРОВ |
| `origin` (StrategyConfig) | strategy_api.py:992-1017; legacy: strategy.py:132-174 | 'regression_harness' — единственный легальный origin legacy-адаптера; 'engine' — общий путь Stage A | метаданные происхождения конфигурации |
| `profile_id`/`profile_version`/`profile_hash`/`resolved_config_hash`/`activated_at_utc` | strategy_profiles/models.py:168-266 (identity_block :247-261) | identity Stage G; activated_at_utc в хеши НЕ входит | идентичность профиля |
| `run_id` / `data_sha256` / `bundle_id` / `report_sha256` | report.py:159-184; data_feed.py:273-274; engine.py:233-248 | производные отпечатки прогона | производные |
| identity core G.2 | research/identity_sidecar.py:55-118 | spec_fingerprint + все хеши конфигураций + данные + adapter_version + stage_anchors; identity_core_sha256 без времени | идентичность исследования |
| `PROFILE` (live) | config.py:76 | "FORCE_TRADE" — ветка переопределяет 9 параметров входа (config.py:78-87); FORCE_TRADE сознательно НЕ перенесён в Stage A/G (profiles.py:15-18) | NOT-SAFE: принятый baseline, импорт-время |
| Секреты/токены | config.py:14-19, :144 | TINKOFF_*, TELEGRAM_*, STARTING_BALANCE из окружения | N/A (никогда не входят в параметры/хеши) |
| `USE_SANDBOX` / `ENABLE_TELEGRAM` | config.py:22-23 | True/True; validate(): USE_SANDBOX=False запрещён (config.py:162-163) | N/A (режим безопасности) |
| `API_RETRY_COUNT`/`API_RETRY_DELAY_SECONDS`/`API_REQUEST_TIMEOUT_SECONDS`/`API_CALL_DELAY_SECONDS` | config.py:124-127 | 3/5/10/0.03 | N/A (брокерская инфраструктура; в движке отсутствует) |
| `TRADING_CYCLE_SECONDS` / `CANDLES_LOOKBACK_DAYS` | config.py:130-131 | 30 / 2 | N/A (инфраструктура live) |
| `RECONCILE_CONFIRM_MIN_AGE_SECONDS` | config.py:141 | 30 (getattr-fallback) | N/A |
| `BUILD_VERSION` | config.py:49 | "v2.3.2-stage1" | N/A |

---

## 9. Итоговая классификация (ТЗ H.1 §4A)

| Категория | Состав | Обоснование |
|---|---|---|
| **USER-CONFIG (через Stage G профиль)** — 13 ключей | stop_loss_fraction, take_profit_fraction, risk_per_trade_fraction, max_position_notional_fraction, commission_rate, slippage_rate, figi, ticker, initial_cash, lot_size, contract_multiplier, expected_candle_interval_seconds, gap_policy | схема `strategy_profile_v1` (strategy_profiles/models.py:59-82); валидация validation.py:59-147; переключение без изменения Stage A–F доказано Stage G |
| **USER-CONFIG (через Stage A контракт)** — 14 ключей входа | MA_FAST_PERIOD, MA_SLOW_PERIOD, TREND_FILTER_MA_PERIOD, BB_PERIOD, BB_STD_DEV, RSI_PERIOD, RSI_OVERSOLD, RSI_OVERBOUGHT, MIN_CANDLES_FOR_SIGNAL, ADX_PERIOD, ADX_TREND_THRESHOLD, ADX_HYSTERESIS_CANDLES, VOLUME_SPIKE_FACTOR, VOLUME_CONFIRMATION_WINDOW | контракт ParamSpec (strategy_api.py:614-746) готов принимать пользовательские значения; НО принятый legacy-адаптер ограничивает значения 3 историческими профилями (build_regression_config, origin='regression_harness'); новые значения = новая стратегия (ТЗ G.1 §12, G.2) |
| **ENGINE-ONLY** | calendar, PRICE_MAX_AGE_SECONDS | вне схем v1 по принятому решению; calendar в G.2 передаётся через фид |
| **RUNTIME-ONLY** (live-зона, ~24 параметра) | секции 3.2, 4, 5.2, 6 (live), 8 (инфраструктура) | потребители — принятые live-модули; исторический движок их не читает; зона механизмов Stage G/H не затрагивается |
| **NOT-SAFE** | PROFILE="FORCE_TRADE" и значения ветки (config.py:76-87), COMMISSION_MODE (config.py:59) | изменение меняет поведение принятого baseline / импорт-время config.py; FORCE_TRADE не переносится (Stage A profiles.py:15-18) |
| **N/A** | identity-поля, производные хеши, drop_incomplete, SizingInput.*, секреты, API-инфраструктура, BUILD_VERSION, POSITION_QUANTITY_IS_LOTS | не являются переключаемыми параметрами стратегии |
| **ОТСУТСТВУЮТ в исходниках** (потребуются добавить в будущем — ТЗ H.1 §4A) | спред-фильтр; частичная фиксация; выход по времени; трейлинг в движке; MACD/EMA; портфельные лимиты в движке; мульти-инструментность движка | фиксация отсутствия; каждый — предмет отдельного этапа с собственной приёмкой |

Сводные числа: 13 (SIM) + 14 (ENTRY) = 27 параметров составляют
пользовательский конфигурационный контур; ~24 live-параметра вне его;
6 элементов ENGINE-ONLY/N/A-специфичных движка; ни одного параметра
в исходниках не «придумано» — каждый элемент таблиц имеет фактическое
место в коде (см. NO_CHANGES_PROOF.txt, раздел «верификация»).

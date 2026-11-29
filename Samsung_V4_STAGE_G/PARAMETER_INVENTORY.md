# SAMSUNG V4 — STAGE G — PARAMETER INVENTORY

Полная инвентаризация параметров (ТЗ Stage G §3), выполненная ДО
написания кода. Зоны: (1) live-конфигурация `config.py` и её
потребители; (2) legacy-адаптер стратегии (Stage A); (3)
исследовательский конфигурационный контур (Stage A.2 / D / E).
Для каждого параметра: расположение, значение, модуль, тип,
единицы, потребитель, пригодность для профиля, валидация, риск.

Вердикт по границам (обоснование — ARCHITECTURE_AUDIT.md §4):
в профиль включены ТОЛЬКО 13 параметров EngineConfig (6
стратегических: Exit/Risk/Execution + 7 обязательного контекста
прогона). Всё остальное НЕ пригодно для безопасного переключения
без изменения контрактов Stage A–F и в профиль не перенесено.

## Зона 1 — LIVE-КОНФИГУРАЦИЯ (config.py @ HEAD 7ab2b360…)

Активное значение фильтров: `PROFILE = "FORCE_TRADE"` (краткая
техническая фиксация; Stage G его не использует, не переносит и
F-профиль в реестр профилей НЕ включает — ТЗ §8, §1).

| Parameter ID | Current location | Current value | Module | Data type | Unit | Runtime consumer | Profile eligible | Validation | Risk |
|---|---|---|---|---|---|---|---|---|---|
| PROFILE | config.py:76 | "FORCE_TRADE" | Entry (фильтры) | str | — | config.py (ветки ветвления) | НЕТ (live-зона; механизм Stage G не изменяет config.py) | ветки PROFILE, иначе RuntimeError | неверный профиль = отказ старта (fail-closed) |
| ADX_TREND_THRESHOLD | config.py:79 (ветка) | 5 | Entry | int | уровень ADX | strategy.py(1) | НЕТ (live-зона) | нет явной | порог тренда меняет сигналы |
| ADX_HYSTERESIS_CANDLES | config.py:80 (ветка) | 1 | Entry | int | свечи | strategy.py(3) | НЕТ (live-зона) | нет явной | гистерезис режима тренда |
| VOLUME_SPIKE_FACTOR | config.py:81 (ветка) | 0.0 | Entry | float | множитель | strategy.py(2) | НЕТ (live-зона) | нет явной | подтверждение объёмом |
| MA_FAST_PERIOD (ветка) | config.py:82 | 2 | Entry | int | свечи | strategy.py(3) | НЕТ | нет | период MA быстрой |
| MA_SLOW_PERIOD (ветка) | config.py:83 | 3 | Entry | int | свечи | strategy.py(4) | НЕТ | нет | период MA медленной |
| TREND_FILTER_MA_PERIOD (ветка) | config.py:84 | 5 | Entry | int | свечи | strategy.py(2) | НЕТ | нет | период MA100-фильтра |
| RSI_OVERSOLD (ветка) | config.py:85 | 50 | Entry | int | уровень | strategy.py(2) | НЕТ | нет | зона перепроданности |
| RSI_OVERBOUGHT (ветка) | config.py:86 | 50 | Entry | int | уровень | strategy.py(2) | НЕТ | нет | зона перекупленности |
| MIN_CANDLES_FOR_SIGNAL (ветка) | config.py:87 | 10 | Entry | int | свечи | main.py(2), strategy.py(1) | НЕТ | нет | минимум истории |
| MA_FAST_PERIOD | config.py:64 | 9 | Entry | int | свечи | strategy.py(3) | НЕТ (live-зона) | нет | период MA быстрой |
| MA_SLOW_PERIOD | config.py:65 | 21 | Entry | int | свечи | strategy.py(4) | НЕТ | нет | период MA медленной |
| TREND_FILTER_MA_PERIOD | config.py:66 | 100 | Entry | int | свечи | strategy.py(2) | НЕТ | нет | MA-фильтр тренда |
| BB_PERIOD | config.py:67 | 20 | Entry | int | свечи | strategy.py(2) | НЕТ | нет | период Bollinger |
| BB_STD_DEV | config.py:68 | 2 | Entry | int | STD | strategy.py(1) | НЕТ | нет | ширина канала BB |
| RSI_PERIOD | config.py:69 | 14 | Entry | int | свечи | strategy.py(2) | НЕТ | нет | период RSI |
| RSI_OVERBOUGHT | config.py:70 | 70 | Entry | int | уровень | strategy.py(2) | НЕТ | нет | зона перекупленности |
| RSI_OVERSOLD | config.py:71 | 30 | Entry | int | уровень | strategy.py(2) | НЕТ | нет | зона перепроданности |
| MIN_CANDLES_FOR_SIGNAL | config.py:72 | 60 | Entry | int | свечи | main.py(2), strategy.py(1) | НЕТ | нет | минимум истории |
| ADX_PERIOD | config.py:73 | 14 | Entry | int | свечи | strategy.py(3) | НЕТ | нет | период ADX |
| VOLUME_CONFIRMATION_WINDOW | config.py:121 | 20 | Entry | int | свечи | strategy.py(1) | НЕТ | нет | окно объёмного подтверждения |
| RISK_PER_TRADE | config.py:32 | 0.01 | Risk | float | доля капитала | risk_manager.py(1) | НЕТ (live-зона) | нет явной | бюджет риска на сделку |
| MIN_STOP_LOSS_PERCENT | config.py:33 | 0.005 | Exit | float | доля цены | risk_manager.py(2) | НЕТ | нет | нижняя граница стопа |
| STOP_LOSS_PERCENT | config.py:34 | 0.012 | Exit | float | доля цены | risk_manager.py(2) | НЕТ | нет | базовый стоп |
| TAKE_PROFIT_RATIO | config.py:35 | 2.0 | Exit | float | ×стоп | risk_manager.py(1) | НЕТ | нет | TP = SL×ratio |
| ATR_STOP_MULTIPLIER | config.py:36 | 1.5 | Exit | float | ×ATR | risk_manager.py(1) | НЕТ | нет | ATR-надбавка стопа |
| ATR_PERIOD_INTRADAY | config.py:37 | 20 | Exit | int | свечи | risk_manager.py(1) | НЕТ | нет | период ATR интрадей |
| ATR_PERIOD | config.py:38 | 14 | Exit | int | свечи | screener.py(1) | НЕТ | нет | период ATR дневной |
| MAX_ATR_STOP_PERCENT | config.py:39 | 0.03 | Exit | float | доля цены | risk_manager.py(2) | НЕТ | нет | кэп ATR-стопа |
| MAX_POSITION_SHARE_PER_INSTRUMENT | config.py:40 | 0.2 | Risk | float | доля | risk_manager.py(1) | НЕТ | нет | доля инструмента |
| MAX_TOTAL_EXPOSURE | config.py:41 | 0.6 | Risk | float | доля портфеля | risk_manager.py(1) | НЕТ | нет | суммарная экспозиция |
| MAX_TRADES_PER_INSTRUMENT_PER_DAY | config.py:42 | 5 | Risk | int | сделок/день | risk_manager.py(1) | НЕТ | нет | дневной лимит сделок |
| BE_TRAIL_ENABLED | config.py:50 | False | Exit | bool | — | main.py(3), execution.py(2) | НЕТ | нет | выключатель безубытка/трейлинга |
| BE_TRIGGER_R | config.py:51 | 1.0 | Exit | float | ×R | execution.py(2) | НЕТ | нет | триггер безубытка |
| TRAIL_ATR_PERIOD | config.py:52 | 14 | Exit | int | свечи | main.py(1) | НЕТ | нет | период ATR трейлинга |
| TRAIL_ATR_MULTIPLIER | config.py:53 | 3.0 | Exit | float | ×ATR | execution.py(2) | НЕТ | нет | дистанция трейлинга |
| POSITION_QUANTITY_IS_LOTS | config.py:56 | True | Execution | bool | — | не используется (config only) | НЕТ | нет | семантика get_positions() |
| COMMISSION_MODE | config.py:59 | "TRADER" | Execution | str | — | config.py (выражение) | НЕТ | нет | выбор тарифа комиссии |
| COMMISSION_PER_SIDE | config.py:60 | 0.0005 (TRADER) | Execution | float | доля notional/сторона | main.py(2), risk_manager.py(1), execution.py(1) | НЕТ | нет | комиссия за сторону |
| SLIPPAGE_PERCENT | config.py:61 | 0.0002 | Execution | float | доля цены | risk_manager.py(1), execution.py(1) | НЕТ | нет | оценка проскальзывания |
| TOP_VOLATILE_INSTRUMENTS_COUNT | config.py:26 | 10 | Screening | int | инструментов | screener.py(1) | НЕТ | нет | размер скрин-списка |
| VOLATILITY_PERIOD_DAYS | config.py:27 | 30 | Screening | int | дней | screener.py(2) | НЕТ | нет | окно волатильности |
| VOLATILITY_REFRESH_HOURS | config.py:28 | 24 | Screening | int | часов | screener.py(1) | НЕТ | нет | период обновления |
| MIN_DAILY_TURNOVER_RUB | config.py:29 | 10_000_000 | Screening | int | RUB | screener.py(1) | НЕТ | нет | минимальный оборот |
| API_RETRY_COUNT | config.py:124 | 3 | Infrastructure | int | попыток | tinkoff_client.py(2) | НЕТ (инфраструктура) | нет | повторы API |
| API_RETRY_DELAY_SECONDS | config.py:125 | 5 | Infrastructure | int | секунд | screener.py(3), tinkoff_client.py(1) | НЕТ | нет | пауза повтора |
| API_REQUEST_TIMEOUT_SECONDS | config.py:126 | 10 | Infrastructure | int | секунд | tinkoff_client.py(3) | НЕТ | нет | таймаут запроса |
| API_CALL_DELAY_SECONDS | config.py:127 | 0.03 | Infrastructure | float | секунд | screener.py(1), tinkoff_client.py(2) | НЕТ | нет | пауза между вызовами |
| TRADING_CYCLE_SECONDS | config.py:130 | 30 | Infrastructure | int | секунд | main.py(3) | НЕТ | нет | период цикла |
| CANDLES_LOOKBACK_DAYS | config.py:131 | 2 | Infrastructure | int | дней | main.py(1) | НЕТ | нет | глубина свечей |
| RECONCILE_CONFIRM_MIN_AGE_SECONDS | config.py:141 | 30 (=TRADING_CYCLE_SECONDS) | Infrastructure | int | секунд | main.py(1) | НЕТ | getattr-fallback | минимальный возраст подтверждения reconcile |
| USE_SANDBOX | config.py:22 | True | Infrastructure | bool | — | main.py(2), safe_start.py(2) | НЕТ (режим; безопасный старт) | validate(): False запрещён | запрет non-sandbox |
| ENABLE_TELEGRAM | config.py:23 | True | Infrastructure | bool | — | main.py(4) | НЕТ | validate() | телеметрия |
| TINKOFF_API_TOKEN, TINKOFF_READONLY_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, TINKOFF_ACCOUNT_ID, TELEGRAM_ALLOWED_USER_ID, STARTING_BALANCE | config.py:14–19, 144 | из env | Infrastructure | str | — | main.py, validate() | НЕТ (секреты/учётные данные; в профили НЕ входят) | validate(): обязательность | утечка/отсутствие токенов = отказ старта |
| BUILD_VERSION | config.py:49 | "v2.3.2-stage1" | Metadata | str | — | main.py getattr | НЕТ | нет | метка сборки |

## Зона 2 — LEGACY-АДАПТЕР СТРАТЕГИИ (Stage A; strategies/legacy_samsung_v4/)

Базовые значения `params.json::shared_params` (в точности из
baseline config.py 884cefd…; идентичность проверена принятым
тестом G-5 Stage A) и исторические профили `profiles.py`
(SANDBOX_TEST / TECH_CHECK / CONSERVATIVE — исторические
регрессионные данные; по умолчанию НЕ выбирается ни один;
FORCE_TRADE сознательно отсутствует — решение Stage A).

| Parameter ID | Current location | Current value | Module | Data type | Unit | Runtime consumer | Profile eligible | Validation | Risk |
|---|---|---|---|---|---|---|---|---|---|
| (shared) MA_FAST_PERIOD | params.json:6 | 9 | Entry | int | свечи | legacy strategy.py | НЕТ — фиксировано контрактом Stage A: адаптер читает params.json/profiles.py; точки инъекции внешних параметров в принятом коде НЕТ | params.json + G-5 | изменение потребовало бы правки Stage A (запрещено §11) |
| (shared) MA_SLOW_PERIOD | params.json:7 | 21 | Entry | int | свечи | legacy strategy.py | НЕТ (см. выше) | params.json + G-5 | — |
| (shared) TREND_FILTER_MA_PERIOD | params.json:8 | 100 | Entry | int | свечи | legacy strategy.py | НЕТ | params.json + G-5 | — |
| (shared) BB_PERIOD | params.json:9 | 20 | Entry | int | свечи | legacy strategy.py | НЕТ | params.json + G-5 | — |
| (shared) BB_STD_DEV | params.json:10 | 2 | Entry | int | STD | legacy strategy.py | НЕТ | params.json + G-5 | — |
| (shared) RSI_PERIOD | params.json:11 | 14 | Entry | int | свечи | legacy strategy.py | НЕТ | params.json + G-5 | — |
| (shared) RSI_OVERBOUGHT | params.json:12 | 70 | Entry | int | уровень | legacy strategy.py | НЕТ | params.json + G-5 | — |
| (shared) RSI_OVERSOLD | params.json:13 | 30 | Entry | int | уровень | legacy strategy.py | НЕТ | params.json + G-5 | — |
| (shared) MIN_CANDLES_FOR_SIGNAL | params.json:14 | 60 | Entry | int | свечи | legacy strategy.py | НЕТ | params.json + G-5 | — |
| (shared) ADX_PERIOD | params.json:15 | 14 | Entry | int | свечи | legacy strategy.py | НЕТ | params.json + G-5 | — |
| (shared) VOLUME_CONFIRMATION_WINDOW | params.json:16 | 20 | Entry | int | свечи | legacy strategy.py | НЕТ | params.json + G-5 | — |
| (профили) ADX_TREND_THRESHOLD / ADX_HYSTERESIS_CANDLES / VOLUME_SPIKE_FACTOR / MA_FAST / MA_SLOW / TREND_FILTER / RSI_OS / RSI_OB / MIN_CANDLES | profiles.py:49–82 | SANDBOX_TEST: 15/1/0.0/5/13/50/40/60/60; TECH_CHECK: 20/1/1.0/9/21/100/30/70/60; CONSERVATIVE: 25/2/1.5/9/21/100/30/70/60 | Entry | int/float | — | build_regression_params() — ТОЛЬКО явный вызов | НЕТ — исторические данные Stage A, механизм Stage G их не заменяет и не пересекается (без дефолтного выбора) | G-5 (Stage A) | смешение с Stage G-профилями исключено раздельностью контуров |

## Зона 3 — ИССЛЕДОВАТЕЛЬСКИЙ КОНТУР (Stage A.2 / D / E)

### 3.1 EngineConfig (historical_engine/models.py, Stage E) — ПРИГОДНЫ И ВКЛЮЧЕНЫ

Единственный источник параметров симуляции/риска в принятом
конвейере: RiskIntegration строит Stage D RiskPolicy из
EngineConfig.risk_per_trade_fraction / max_position_notional_fraction;
Execution/Ledger/Report берут издержки и защитные доли из
EngineConfig. Baseline-значения — точные значения принятой
канонической конфигурации (tests/stage_e_tools.py::make_engine_config).

| Parameter ID | Current location | Current value (BASELINE) | Module | Data type | Unit | Runtime consumer | Profile eligible | Validation | Risk |
|---|---|---|---|---|---|---|---|---|---|
| stop_loss_fraction | models.py:373 (EngineConfig) | 0.02 | Exit | float | доля входа | EngineConfig → positions stop_price → ExitService/Execution | ДА (strategy-группа) | (0; 1] (Stage E; Stage D через protective_stop) | завышенный стоп = частые выходы; заниженный = крупные потери на сделку |
| take_profit_fraction | models.py:374 | None (TP ЯВНО отключён) | Exit | float/None | доля входа | EngineConfig → positions take_price | ДА (strategy-группа) | (0; 1] или None | None-пофикс умолчания менять нельзя без согласования |
| risk_per_trade_fraction | models.py:379 | 0.01 | Risk | float | доля капитала | EngineConfig → RiskIntegration → RiskPolicy (Stage D) | ДА (strategy-группа) | (0; 1] (Stage D RiskPolicy._validate_fraction) | риск на сделку; >1 отклоняется Stage D |
| max_position_notional_fraction | models.py:380 | 0.5 | Risk | float | доля капитала | EngineConfig → RiskIntegration → RiskPolicy (Stage D, notional-кэп) | ДА (strategy-группа) | (0; 1] (Stage D) | notional-лимит позиции |
| commission_rate | models.py:371 | 0.001 | Execution | float | доля notional/сторона | EngineConfig → Execution/Ledger (PnL) | ДА (strategy-группа) | [0; 1) (Stage E, allow_zero) | завышение = занижение PnL (консервативно), занижение = завышение PnL |
| slippage_rate | models.py:372 | 0.0005 | Execution | float | доля цены/сторона | EngineConfig → Execution (adverse-only, Stage E/E.1) | ДА (strategy-группа) | [0; 1) (Stage E, allow_zero) | adverse-only модель; 0 = идеальное исполнение |
| figi | models.py:369 | "TESTFIGI1" | Run setup | str | — | feed/ledger/report идентичность | ДА (run-группа; TEST-ONLY идентичность унаследована от принятого исследовательского контура) | непустая строка | неверный FIGI ломает идентичность инструмента |
| ticker | models.py:370 | "TEST" | Run setup | str | — | отчёт/диагностика | ДА (run-группа) | непустая строка | косметика отчёта |
| initial_cash | models.py:370 | 100000.0 | Run setup | float | валюта портфеля | PortfolioLedger | ДА (run-группа) | конечное число > 0 (bool запрещён) | 0/отрицательный → отказ Stage E |
| lot_size | models.py:377 | 10 | Run setup | int | акций/лот | Stage D floor до лота; Execution | ДА (run-группа) | int > 0 (bool запрещён) | неверный лот искажает сайзинг |
| contract_multiplier | models.py:378 | 1.0 | Run setup | float | ×notional | Stage D/Execution | ДА (run-группа) | конечное число > 0 | не-1 для акций искажает notional |
| expected_candle_interval_seconds | models.py:381 | None (контроль только хронологии) | Run setup (data policy) | int/None | секунд | HistoricalDataFeed (контроль пропусков; Stage E.1 calendar) | ДА (run-группа) | положительный int или None | рассинхрон с фидом → инциденты классификации пропусков |
| gap_policy | models.py:382 | "REPORT" | Run setup (data policy) | str | — | HistoricalDataFeed (REPORT/STRICT) | ДА (run-группа) | точно 'REPORT'|'STRICT' | STRICT строже: подтверждённый пропуск = ошибка сборки |

### 3.2 Не включённые элементы исследовательского контура

| Parameter ID | Current location | Current value | Module | Profile eligible | Причина |
|---|---|---|---|---|---|
| strategy_id / strategy_version | strategy_api.StrategyConfig (Stage A.2) | из стратегии ("stage_e_scripted" и т.п.) | Identity | НЕТ | идентичность стратегии, а не параметр; меняется только с новой стратегией (новый этап) |
| config_hash | attribution.py / StrategyConfig | вычисляется | Identity | НЕТ | производное значение (fingerprint конфигурации Stage A.2), не источник |
| risk_policy_hash | strategy_risk.compute_risk_policy_hash | вычисляется | Identity | НЕТ | производный fingerprint Stage D фактических долей |
| RiskPolicy.strategy_id / config_hash | strategy_risk.py:578–579 | привязка | Identity | НЕТ | жёсткая привязка политики к стратегии/конфигурации (Stage D контракт) |
| SizingInput.* (entry_price, protective_stop_price, side…) | strategy_risk.py | данные сделки | Runtime data | НЕТ | данные цикла, не конфигурация |
| calendar (TradingCalendar) | EngineConfig.calendar (Stage E.1) | None в канонической конфигурации | Data policy | НЕТ (схема v1) | объект с собственным SHA-256; включение в профиль v1 признано избыточным риском; расширение схемы — отдельное согласованное решение |
| ACTIVE_STRATEGY | engine.json / engine_config.py (Stage A) | null (UNCONFIGURED) | Strategy selection | НЕТ | выбор СТРАТЕГИИ (fail-closed Stage A), не параметров; механизм Stage G не пересекается |
| ENGINE_SCHEMA_VERSION | engine.json:6 | 1 | Metadata | НЕТ | версия схемы Stage A |

## Итог отбора

* В профиль (схема strategy_profile_v1) включены РОВНО 13
  параметров: 6 стратегических (Exit: stop_loss_fraction,
  take_profit_fraction; Risk: risk_per_trade_fraction,
  max_position_notional_fraction; Execution: commission_rate,
  slippage_rate) + 7 обязательного run-контекста (figi, ticker,
  initial_cash, lot_size, contract_multiplier,
  expected_candle_interval_seconds, gap_policy).
* НЕ включены (полный список причин выше): все 60+ live-параметров
  config.py (зона Stage 0/A–F, потребители в main.py/strategy.py/
  risk_manager.py/execution.py/screener.py; переключение потребовало
  бы изменения принятых модулей), 20 параметров legacy-адаптера
  Stage A (контракт фиксирован params.json/profiles.py; исторические
  профили Stage A не заменяются механизмом Stage G), identity/
  производные значения (хеши), данные цикла (SizingInput), календарь
  Stage E.1, выбор стратегии ACTIVE_STRATEGY.
* FORCE_TRADE не перенесён ни как профиль, ни как значение (§8, §1);
  активное значение PROFILE в config.py упомянуто только как краткая
  техническая фиксация.
* Пустых заполнений нет: baseline-профиль собран ТОЛЬКО из
  существующих принятых значений (§8). Формирование профиля из
  принятой конфигурации возможно и доказано паритетом (§10).

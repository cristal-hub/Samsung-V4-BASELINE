# SAMSUNG V4 — STAGE F — PARAMETER INVENTORY

Инвентаризация существующих параметров стратегии (ТЗ Stage F §8).
НИЧЕГО не менялось: никаких новых профилей, никаких изменений значений,
никакой оптимизации. Результат — документированная карта для будущего
этапа переключения профилей.

Источники: `candidate/config.py` @ b6bcc5bc, `candidate/strategy.py`,
`candidate/risk_manager.py`, `candidate/historical_engine/models.py`
(EngineConfig), `candidate/strategy_api.py` (ParamSpec).

## 1. Где хранятся параметры

| Место | Что хранит | Кто читает |
|---|---|---|
| `config.py` | все live-параметры + PROFILE-свитч (4 профиля) | strategy.py, risk_manager.py, screener.py, main.py |
| `EngineConfig` (historical_engine/models.py) | параметры СИМУЛЯЦИИ (исполнение/издержки/риск-лимиты Stage D) | исторический движок; config.py НЕ читает |
| `StrategyConfig` + ParamSpec (strategy_api.py) | параметры стратегии контракта Stage A (валидация типов/границ, config_hash) | движок, Stage D атрибуция |
| Хардкод в коде | см. §6 | — |

## 2. Параметры Entry (входа)

| Параметр | Значение на HEAD | Комментарий |
|---|---|---|
| PROFILE | "FORCE_TRADE" | **активный профиль** — свитч всех порогов ниже |
| MA_FAST_PERIOD | 9 (FORCE_TRADE: 2) | быстрая MA |
| MA_SLOW_PERIOD | 21 (FORCE_TRADE: 3) | медленная MA |
| TREND_FILTER_MA_PERIOD | 100 (FORCE_TRADE: 5) | фильтр MA100 |
| BB_PERIOD | 20 | полосы Боллинджера (RANGE-режим) |
| BB_STD_DEV | 2 | ширина полос |
| RSI_PERIOD | 14 | RSI |
| RSI_OVERBOUGHT | 70 (FORCE_TRADE: 50) | верхняя зона |
| RSI_OVERSOLD | 30 (FORCE_TRADE: 50) | нижняя зона |
| MIN_CANDLES_FOR_SIGNAL | 60 (FORCE_TRADE: 10) | минимум свечей для сигнала |
| ADX_PERIOD | 14 | период ADX (режим TREND/RANGE) |
| ADX_TREND_THRESHOLD | 25 (FORCE_TRADE: 5) | порог тренда |
| ADX_HYSTERESIS_CANDLES | 2 (FORCE_TRADE: 1) | подтверждение смены режима |
| VOLUME_SPIKE_FACTOR | 1.5 (FORCE_TRADE: 0.0) | множитель объёмного подтверждения |
| VOLUME_CONFIRMATION_WINDOW | 20 | окно среднего объёма |

Категория: **Entry-фильтры**. Кандидаты на Strategy Profile: ВСЕ —
уже сгруппированы PROFILE-свитчем (см. §7).

## 3. Параметры Exit (выхода)

| Параметр | Значение | Комментарий |
|---|---|---|
| STOP_LOSS_PERCENT | 0.012 | базовый стоп 1.2% (risk_manager.calculate_sl_tp) |
| MIN_STOP_LOSS_PERCENT | 0.005 | нижняя граница стопа |
| TAKE_PROFIT_RATIO | 2.0 | TP = SL-дистанция × 2 |
| ATR_STOP_MULTIPLIER | 1.5 | ATR-надбавка к стопу |
| ATR_PERIOD_INTRADAY | 20 | период ATR для интрадей-стопа |
| ATR_PERIOD | 14 | период ATR (общий) |
| MAX_ATR_STOP_PERCENT | 0.03 | кэп ATR-стопа 3% |
| BE_TRAIL_ENABLED | False | безубыток/трейлинг (v2.3.0-stage1) — ВЫКЛЮЧЕНЫ |
| BE_TRIGGER_R | 1.0 | (неактивен при BE_TRAIL_ENABLED=False) |
| TRAIL_ATR_PERIOD / TRAIL_ATR_MULTIPLIER | 14 / 3.0 | (неактивны) |

Категория: **Exit-уровни** (live). В историческом движке уровни задаются
EngineConfig.stop_loss_fraction / take_profit_fraction (см. §5) —
ЭТО ЗАДОКУМЕНТИРОВАННОЕ РАСХОЖДЕНИЕ (Parity Matrix 4.3).

## 4. Параметры Risk (риска)

| Параметр | Значение | Комментарий |
|---|---|---|
| RISK_PER_TRADE | 0.01 | 1% капитала на сделку |
| MAX_POSITION_SHARE_PER_INSTRUMENT | 0.2 | кэп 20% на инструмент |
| MAX_TOTAL_EXPOSURE | 0.6 | кэп 60% суммарной экспозиции |
| MAX_TRADES_PER_INSTRUMENT_PER_DAY | 5 | дневной лимит сделок |
| POSITION_QUANTITY_IS_LOTS | True | семантика get_positions() |

Категория: **Risk-limits (live RiskManager)**. В движке роль лимитов
исполняют EngineConfig.risk_per_trade_fraction /
max_position_notional_fraction (Stage D); дневные лимиты и портфельная
экспозиция в движке НЕ моделируются (Parity Matrix 4.5).

## 5. Параметры Execution (исполнения)

| Параметр | Значение | Комментарий |
|---|---|---|
| COMMISSION_MODE | "TRADER" | режим комиссии |
| COMMISSION_PER_SIDE | 0.0005 | комиссия за сторону |
| SLIPPAGE_PERCENT | 0.0002 | проскальзывание (оценка) |
| TRADING_CYCLE_SECONDS | 30 | цикл live-мониторинга |
| CANDLES_LOOKBACK_DAYS | 2 | глубина свечей в live-цикле |
| API_RETRY_COUNT / DELAY / TIMEOUT / CALL_DELAY | 3 / 5s / 10s / 0.03s | live-инфраструктура (в движке не используется) |
| USE_SANDBOX | True | флаг live-конфигурации |

Движок: `EngineConfig.initial_cash, commission_rate, slippage_rate,
lot_size, contract_multiplier` — задаются явно на прогон.
Соответствие live↔engine при паритетном прогоне:
commission_rate = COMMISSION_PER_SIDE; slippage_rate = SLIPPAGE_PERCENT;
stop_loss_fraction ≈ STOP_LOSS_PERCENT; take_profit_fraction =
STOP_LOSS_PERCENT × TAKE_PROFIT_RATIO; risk_per_trade_fraction =
RISK_PER_TRADE. (Соответствие задокументировано; авто-импорта НЕТ и
не должно быть — движок развязан от config.py.)

## 6. Параметры, жёстко прописанные в коде (hardcoded)

| Место | Значение | Смысл |
|---|---|---|
| strategy.py `_volume_confirmation` | `window < 3` | минимальное окно объёма |
| strategy.py `_prepare_dataframe` | колонки OHLCV | обязательная схема |
| risk_manager.py `calculate_sl_tp` | формулы уровней | геометрия SL/TP |
| screener.py | TOP_VOLATILE_INSTRUMENTS_COUNT=10 используется напрямую | размер выборки |
| historical_engine models/execution | доли-валидации [0;1), floor-лот | константы модели (приняты Stage E/D) |
| tests/stage_e_tools make_engine_config | 0.001/0.0005/0.02/lot 10/… | тестовая конфигурация по умолчанию |
| main.py | тайминги цикла, retry-логика | live-инфраструктура |

## 7. Карта для будущего этапа переключения профилей

* Существующий PROFILE-свитч (FORCE_TRADE / SANDBOX_TEST / TECH_CHECK /
  CONSERVATIVE) — готовая группировка Entry-порогов; расширение до
  полного Strategy Profile (Entry+Exit+Risk+Execution) возможно БЕЗ
  изменения стратегии: значения уже централизованы в config.py, а
  контракт Stage A (StrategyConfig + ParamSpec + config_hash) приёмает
  параметризацию с валидацией и атрибуцией.
* Для движка будущий профиль = кортеж (StrategyConfig Stage A,
  EngineConfig); никаких новых механизмов не требуется.
* ВАЖНО (зафиксировано): активный профиль на HEAD — FORCE_TRADE
  (ослабленные пороги для технической проверки живости механики).
  Исследовательские прогоны должны ЯВНО задавать профиль/параметры
  (например, CONSERVATIVE) через StrategyConfig, НЕ переключая config.py.
* Ничего из перечисленного на Stage F не менялось.

## 8. Вывод

Инвентаризация полная: 15 Entry-параметров, 9 Exit-параметров,
5 Risk-параметров, 11 Execution/инфраструктурных параметров, 7 точек
хардкода. Карта пригодна для этапа переключения профилей без изменения
торговой логики. Статус: PASS.

# SAMSUNG V4 — STAGE F — ARCHITECTURE AUDIT

Read-only инвентаризация и аудит архитектуры (ТЗ Stage F §3).
База аудита: HEAD b6bcc5bc1e49a753d5903884b3d446471d7073d0 репозитория
cristal-hub/Samsung-V4-BASELINE (branch main). Никакой сети во время
исполнения тестов; клонирование репозиториев выполнено ДО прогонов.

## 1. Текущий Samsung V4 candidate (торговое ядро)

Модули candidate/ на HEAD (сверху вниз по потоку данных):

| Модуль | Роль | Готовность |
|---|---|---|
| `screener.py` | отбор ликвидных инструментов (объём/обороты) | готов, тестируется |
| `main.py` | торговый цикл: свечи → сигнал → размер → рыночный ордер → мониторинг позиций; reconcile/persistence | готов (LIVE-зона; в Stage F не запускался) |
| `strategy.py` | StrategyManager: MA 9/21, BB+RSI, ADX-режим, объёмное подтверждение | готов; подключается к движку через адаптер Stage A |
| `config.py` | все параметры + профили FORCE_TRADE/SANDBOX_TEST/TECH_CHECK/CONSERVATIVE | готов; на HEAD активен PROFILE="FORCE_TRADE" (не используется Stage F) |
| `risk_manager.py` | RiskManager: размер по риску+ATR, лимиты позиции/экспозиции/сделок в день, calculate_sl_tp | готов (live-механика) |
| `execution.py` | TinkoffClient, рыночные ордера, обработка частичных исполнений | готов (LIVE-зона) |
| `order_ledger.py` | реестр заявок INTENT/SENT/UNCERTAIN | готов (LIVE-зона) |
| `strategy_api.py` | Stage A контракт: Strategy, StrategyConfig, Signal, ParamSpec, config_hash | принят, готов |
| `strategy_contracts.py` | Stage C контракт: EntryEvaluation/ExitEvaluation/merge/price gate/координатор | принят, готов |
| `strategy_state.py` | Stage B/B.1: StrategyStateManager + StateStore(memory) | принят, готов |
| `strategy_risk.py` | Stage D: Decimal-сайзинг, floor-лот, fail-closed, config_hash атрибуция | принят, готов (НЕИЗМЕНЯЕМ) |
| `attribution.py`, `engine_config.py` | Stage A.1/A.2: атрибуция конфигураций | принят, готов |

## 2. Stage A–D (неизменяемый baseline)

Пакеты `Samsung_V4_STAGE_A…D/` на HEAD содержат принятые деревья и
документацию (манифесты SHA-256, immutability proofs, отчёты тестов).
В рабочем дереве Stage A–D представлены модулями strategy_api /
strategy_contracts / strategy_state / strategy_risk / attribution /
engine_config и 15 тестовыми файлами `tests/test_stage_a*/b*/c*/d*`
(799 тестов). Статус: ЗАМОРОЖЕНО, аудировано, повторные прогоны —
799 passed (см. TEST_RESULTS).

## 3. Интерфейсы Historical Engine (Stage E/E.1) — точка интеграции

Компоненты `candidate/historical_engine/` (11 модулей):

| Компонент | Интеграция с V4 | Оценка |
|---|---|---|
| `HistoricalDataFeed` | источник свечей; feed.from_dataframe — совместим с pandas-свечами V4 (требуется tz-aware индекс) | готов, переиспользуется как есть |
| `TradingCalendar` (E.1) | явный календарь сессий; сети нет | готов, как есть |
| `EventEngine` | фиксированные фазы: исполнение на open → защита внутри свечи → решения на close | готов, как есть |
| `StrategyRunner` | вызывает **Stage A** `Strategy.evaluate_entry` + **Stage C** `EntryEvaluationRunner`/`ExitDecisionCoordinator` + **Stage B.1** state (memory, инъекция часов свечи) | интеграция УЖЕ ВЫПОЛНЕНА через принятые контракты |
| `HistoricalExecutionSimulator` | next-open исполнение, slippage/improvement split, комиссии | готов, как есть |
| `RiskIntegration` | сайзинг СТРОГО через **Stage D** `calculate_position_size` (Decimal, floor-лот) | интеграция УЖЕ ВЫПОЛНЕНА |
| `PortfolioLedger` | виртуальный кэш/позиции/PnL, денежный инвариант | готов, как есть |
| `BacktestReport` | детерминированный отчёт + SHA-256 | готов, как есть |

**Вывод: дублирующих реализаций не требуется.** Движок потребляет
принятые контракты V4 напрямую (`from strategy_api import Strategy…`,
`from strategy_contracts import …`, `from strategy_risk import …`).
Единственная адаптация, необходимая ЛЕГАСИ-стратегии StrategyManager для
прогона в движке, — адаптер Stage A (уже существует: G-1 regression
harness).

**Точное доказательство интеграции legacy-стратегии** (по итогам
архитектурного аудита; синтетическая ScriptedSignalStrategy для этого
доказательства НЕ используется):

* тест: `test_legacy_samsung_v4_regression_config_backtest_deterministic`;
* файл: `tests/test_stage_e_integration.py` (Stage E, принят);
* что делает: реальная legacy-стратегия `LegacySamsungV4Strategy`
  (адаптер Stage A над ОРИГИНАЛЬНЫМ StrategyManager —
  `strategies/legacy_samsung_v4/strategy.py` импортирует baseline
  `strategy.py`) прогоняется через `BacktestEngine` на 150
  детерминированных свечах; два прогона обязаны дать одинаковый
  `report_sha256`; каждая сделка обязана иметь атрибуцию Stage D
  (`risk_policy_hash`);
* команда: `python -m pytest tests/test_stage_e_integration.py::
  test_legacy_samsung_v4_regression_config_backtest_deterministic -v`;
* фактический результат (прогон раунда корректировок Stage F,
  Python 3.12.16): **1 passed** (см. STAGE_F_TEST_RESULTS.txt §LEGACY;
  на Python 3.11.6 — тоже 1 passed).
* Дополнительные доказательства идентичности адаптера с оригиналом
  (Stage A): `tests/test_stage_a_legacy_adapter.py::
  TestBridgeIdentity::test_adapter_equals_direct_legacy_call`
  (выход адаптера == прямой вызов StrategyManager) и golden-набор G-1
  `TestG1GoldenSignals::test_g1_signal_matches_golden` (17 fixture×
  profile комбинаций против записанного эталона) — все passed.

## 4. Strategy Runner (сравнение live vs исторический)

* Live: `main.py` 5260 — `sm.get_signal(df, float(price), drop_incomplete=True)`
  на закрытых свечах; BUY → `rm.calculate_position_size` →
  `client.post_market_order(...)` (немедленный рыночный ордер).
* Historical: `StrategyRunner.evaluate_entry_signal()` — срез
  `[0..i]`, `last_price=close(i)`; решения через координатор Stage C;
  исполнение на open(i+1) (`EventEngine` фаза 1).
* Расхождение момента исполнения — задокументировано в
  PARITY_MATRIX (принятая модель Stage E, не дефект).

## 5. Execution и Ledger

* Live: рыночные заявки через SDK, частичные исполнения, UNCERTAIN-состояния
  (execution.py, order_ledger.py) — детерминированно смоделировать
  невозможно; историческая модель: полные исполнения на open.
* Historical: `HistoricalExecutionSimulator` — полные исполнения,
  slippage ограничен диапазоном свечи, раздельный учёт adverse/improvement
  (E.1), комиссия на каждую сторону; `PortfolioLedger` — fail-closed
  денежный инвариант. Частичные исполнения движком НЕ поддерживаются
  сознательно (документированное ограничение, не расхождение формул).

## 6. Risk Management

* Live `RiskManager.calculate_position_size`: int-лоты,
  риск-бюджет/на-акцию-риск (+фрикшн), ATR-надбавка с кэпом,
  лимит 20% на инструмент, лимит 60% экспозиции, лимит 5 сделок/день.
* Historical: `RiskIntegration` → Stage D `calculate_position_size`:
  Decimal-точность, floor до лота, риск-бюджет/notional-кэп/buying-power,
  атрибуция config_hash (принятый контракт). Дневные лимиты и
  портфельная экспозиция в движке ОТСУТСТВУЮТ (один инструмент на прогон;
  NOT SUPPORTED — см. PARITY_MATRIX 4.5) — задокументировано в
  PARITY_MATRIX/KNOWN_LIMITATIONS. Правила риска НЕ менялись.

## 7. Источники исторических свечей и модели данных

* Движок принимает: `Candle`/`CandleSeries` (объекты), `from_candles`,
  `from_dataframe` (pandas, tz-aware DatetimeIndex, колонки
  open/high/low/close/volume). Валидация OHLC-геометрии, конечности,
  строго возрастающих меток.
* Формат свечей V4 (`_build_candles_df` в main.py): pandas DataFrame с
  OHLCV — совместим с `from_dataframe` при tz-aware индексе.
* MOEX Historical Lab (справочно): нормализованный CSV
  `time,open,high,low,close,volume,is_complete` (1-минутные свечи,
  ISO-метки). Совместимость с движком: тривиальна через
  `from_dataframe` ПОСЛЕ конвертации меток в tz-aware (часовой пояс
  должен быть явным — требование движка). Автоматический перенос кода
  лаборатории не выполнялся (ТЗ §5 источников); изменение лаборатории
  исключено.

## 8. Конфигурации и параметры стратегии

Полная карта — PARAMETER_INVENTORY. Ключевые факты:
* параметры профилей сосредоточены в `config.py` (одна точка, PROFILE-свитч);
* на HEAD активен `PROFILE="FORCE_TRADE"` — исторические прогоны
  Stage F его НЕ используют: параметры переданы ЯВНО через
  `StrategyConfig` (Stage A), движок config.py не читает;
* движок не читает config.py вовсе (развязка по архитектуре).

## 9. Что готово / что адаптировать / какие данные нужны

* **Готово без изменений**: весь исторический движок; контракты
  Stage A/C/B/D; ledger; отчёт.
* **Готово как есть**: детерминированные стратегии Stage A (для
  сценариев); адаптер легаси-стратегии (G-1 harness).
* **Адаптация НЕ требуется**: ни один интерфейс не пришлось расширять.
* **Данные, необходимые движку**: закрытые OHLCV-свечи с tz-aware
  метками; опционально — интервал свечей и явный календарь сессий
  (для календарно-корректного контроля пропусков); конфигурация
  EngineConfig (без умолчаний риска).
* **Возможные расхождения / не поддерживается** (см. PARITY_MATRIX):
  момент исполнения, ATR-стоп, дневные лимиты сделок, частичные
  исполнения, портфельная экспозиция; SHORT-вход — NOT SUPPORTED
  (контракт Stage A не содержит направления; Stage D: UNSUPPORTED_SIDE;
  кодового пути в движке нет — scenarios 17a/17b/17c).

## 10. Выводы аудита

1. Интеграция исторического движка с механикой V4 выполнена и принята
   ещё в Stage E/E.1 через контракты; Stage F подтверждает её тестами
   паритета и не вносит программных изменений.
2. Все критические интерфейсы (сигнал → решение → исполнение → риск →
   ledger → отчёт) детерминированы и покрыты тестами.
3. Расхождения live-механики и исторической модели ЕСТЬ и задокументированы;
   они являются свойствами ПРИНЯТОЙ архитектуры (модели Stage E),
   а не дефектами интеграции.
4. Блокирующих проблем не обнаружено. Статус аудита: PASS.

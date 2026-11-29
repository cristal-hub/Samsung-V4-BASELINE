# SAMSUNG V4 — STAGE G.1 — EXIT / RISK / EXECUTION AUDIT

Аудит групп EXIT, RISK, EXECUTION (ТЗ G.1 §4.B–D): какие параметры
существуют, кто их потребляет, что покрыто Stage G, какие различия
исторической модели и работающего бота. READ-ONLY; ссылки проверены по
коду `bfe8f54ee19c69a94d5b126c9e166ee8e467a8fd`.

## 1. EXIT

### 1.1 Исторический движок (Stage E/E.1) — полный список

| Параметр | Значение BASELINE | Где определён | Где потребляется | Stage G |
|---|---|---|---|---|
| stop_loss_fraction | 0.02 | EngineConfig (historical_engine/models.py:409) | (a) защитный стоп для Stage D: risk_integration.py:123 `stop_price = entry_price * (1.0 - cfg.stop_loss_fraction)`; (b) уровень позиции: execution.py:327; (c) protective evaluator: strategy_runner.py:139–148 (`close <= stop_price` → PROTECTIVE_EXIT STOP_LOSS); (d) внутрисвечная эмуляция: execution.py protect_intra_candle + event_engine.py:136–150; (e) гэп-выход: выход по open гэповой свечи, если open за стопом | INCLUDED |
| take_profit_fraction | None (ЯВНОЕ отключение) | models.py:410 | (a) уровень позиции: execution.py:328–329 `take_price = exec_price * (1.0 + cfg.take_profit_fraction)`; (b) protective evaluator: strategy_runner.py:149–156; (c) внутрисвечная эмуляция (SL приоритетнее TP при неоднозначности: AMBIGUITY_SL_TP_SAME_CANDLE) | INCLUDED |

Механика выхода движка, НЕ являющаяся параметром:

* **Стратегический выход**: SELL-сигнал той же стратегии отображается
  SignalExitEvaluator (strategy_runner.py:53–103): ENTRY_ALLOWED→NO_EXIT
  (оставаться в long), NO_SIGNAL→NO_EXIT, ENTRY_FORBIDDEN→
  STRATEGIC_EXIT (EXIT_TYPE_STRATEGIC_SELL). Логика НЕ копируется —
  вызывается тот же Stage A контракт evaluate_entry. Следствие:
  стратегический выход управляется ВХОДНЫМИ параметрами (Stage A-контур),
  а не Stage G-профилем.
* **Слияние решений** (Stage C): ExitDecisionCoordinator объединяет
  стратегический и защитный оценщики (strategy_runner.py:296–304).
* **Уровни фиксируются на входе**: OpenPosition хранит stop_price/
  take_price (ledger), профиль, разрешённый позже, их не переписывает
  (тест Stage G test_open_position_keeps_original_protective_params,
  test_gap_exit_uses_original_config_levels).

### 1.2 Live-бот — полный список (нет потребителя в движке)

| Параметр | Значение | Формула/потребитель | Примечание |
|---|---|---|---|
| STOP_LOSS_PERCENT | 0.012 | base_stop_distance = entry × max(STOP_LOSS_PERCENT, MIN_STOP_LOSS_PERCENT) (risk_manager.py:238, :124) | базовый стоп |
| MIN_STOP_LOSS_PERCENT | 0.005 | нижняя граница стопа (risk_manager.py:124,238) | |
| ATR_STOP_MULTIPLIER | 1.5 | atr_risk = ATR(ATR_PERIOD_INTRADAY) × 1.5 (risk_manager.py:215–228) | ATR-надбавка |
| ATR_PERIOD_INTRADAY | 20 | период ATR (risk_manager.py:215) | 5-минутные свечи |
| MAX_ATR_STOP_PERCENT | 0.03 | кэп: atr_risk = min(atr_risk, entry × 0.03) (risk_manager.py:130–132,241–243) | |
| TAKE_PROFIT_RATIO | 2.0 | take_profit_distance = base_stop_distance × 2.0 (risk_manager.py:244) | TP = СТОП × 2, НЕ доля входа |
| BE_TRAIL_ENABLED | False | выключатель безубытка/трейлинга (main.py:413,1076,5137; execution.py:187,921–964) | механика ВЫКЛЮЧЕНА |
| BE_TRIGGER_R | 1.0 | триггер безубытка по r_peak (execution.py:935,958) | только при True |
| TRAIL_ATR_PERIOD | 14 | период ATR трейлинга (main.py:1134) | только при True |
| TRAIL_ATR_MULTIPLIER | 3.0 | SL = mfe − 3×ATR (execution.py:946,964) | только при True |

### 1.3 Различие моделей (F-матрица 4.3, принятое состояние)

| Элемент | Live | Движок | Статус Stage F |
|---|---|---|---|
| Формула уровней | ATR-стоп: max(1.2%, ATR×1.5, кэп 3%), TP=SL×2 | фиксированные доли входа | DIVERGENCE-DOCUMENTED |
| Гэп через стоп | обнаружение 30-с циклом → заявка по текущей цене | выход по open гэповой свечи; потеря = рыночный риск | PARTIAL PARITY |
| SL/TP в одной свече | реальный порядок | СТОП первым + флаг | DIVERGENCE-DOCUMENTED |
| Безубыток/трейлинг | есть (выключен) | отсутствует | NOT SUPPORTED (F-матрица, контекст) |

ВЫВОД: Exit охвачен Stage G на 100% НА УРОВНЕ ПАРАМЕТРОВ ДВИЖКА (2/2),
но только в фиксированно-долевой модели. Перенос live-ATR-механики в
профиль невозможен без потребителя (изменение Stage E — запрещено);
профиль переключает уровни, а не модель выхода.

## 2. RISK

### 2.1 Исторический движок → Stage D

Потребитель параметров риска — РОВНО Stage D (strategy_risk.py);
движок не дублирует формулу (risk_integration.py:4–11 — «альтернативной
реализации риск-формулы здесь НЕТ и быть не может»).

| Параметр | Значение BASELINE | Путь | Stage G |
|---|---|---|---|
| risk_per_trade_fraction | 0.01 | EngineConfig (:413) → RiskIntegration (risk_integration.py:70) → RiskPolicy (strategy_risk.py:603–606, валидация _validate_fraction :526: (0; 1.0]) → риск-бюджет формулы сайзинга | INCLUDED |
| max_position_notional_fraction | 0.5 | EngineConfig (:414) → RiskIntegration (:71–73) → RiskPolicy (:607–610) → notional-кэп | INCLUDED |

Не-параметрические элементы Stage D (справочно): policy связана с
( strategy_id, config_hash ) — strategy_risk.py:555–581; policy_hash
фиксируется при создании и перепроверяется verify_policy_hash
(:633–652) — tamper-защита (F-матрица: движок СТРОЖЕ live).
SizingInput — данные цикла, не конфигурация.

Контекст сайзинга из EngineConfig (роль Risk, включены в Stage G как
run-setup): lot_size (:411 → risk_integration.py:142 — floor до лота),
contract_multiplier (:412 → :143), figi (:404 → проверка FIGI Stage D),
initial_cash (:406 → стартовый кэш).

### 2.2 Live-бот

| Параметр | Значение | Потребитель | Движок? |
|---|---|---|---|
| RISK_PER_TRADE | 0.01 | risk_manager.py:104 (риск-бюджет = баланс × 0.01) | семантика совпадает с risk_per_trade_fraction (F-матрица 4.5 EXACT PARITY), но это ДРУГАЯ константа другой зоны |
| MAX_POSITION_SHARE_PER_INSTRUMENT | 0.2 | risk_manager.py:142 (кэп стоимости позиции) | нет (движок: notional-кэп Stage D 0.5 — другой механизм) |
| MAX_TOTAL_EXPOSURE | 0.6 | risk_manager.py:198–201 (суммарная портфельная) | NO — NOT SUPPORTED (прогон = 1 инструмент) |
| MAX_TRADES_PER_INSTRUMENT_PER_DAY | 5 | risk_manager.py:91 (дневной счётчик; persistence export/import :49–85) | NO — NOT SUPPORTED (дневных счётчиков в движке нет) |

### 2.3 Отличия формулы сайзинга (F-матрица 4.5)

PARTIAL PARITY: ядро «риск-бюджет / риск-на-единицу, floor до лота»
совпадает; live добавляет ATR-геометрию стопа и фрикшн
(COMMISSION_PER_SIDE×2 + SLIPPAGE_PERCENT) в per_share_risk
(risk_manager.py:124–132) — движок использует явный защитный стоп
Stage D без этих надбавок. Включение live-надбавок в профиль
невозможно: потребителя в движке нет.

ВЫВОД: Risk охвачен Stage G полностью НА УРОВНЕ Stage D (2/2
переключаемых параметров политики). Live-лимиты (4 шт.) не покрыты;
2 из них принципиально не имеют исторического контрагента.

## 3. EXECUTION

### 3.1 Исторический движок

| Параметр | Значение BASELINE | Потребление | Stage G |
|---|---|---|---|
| commission_rate | 0.001 | вход: execution.py:301 `entry_commission = cfg.commission_rate * entry_notional`; выход — аналогично; per-unit cost для Stage D: risk_integration.py:125–126; отчёт costs (report.py:237) | INCLUDED |
| slippage_rate | 0.0005 | execution.py:248–253 (buy: `open × (1+rate)`, не выше high), :255–260 (sell: `open × (1−rate)`, не ниже low); adverse-only, раздельный учёт improvement (E.1 Correction 2, execution.py:82–220) | INCLUDED |

Модельные механики (не параметры; F-матрица 4.2): момент исполнения
next-open (DIVERGENCE-DOCUMENTED), ограничение цены диапазоном свечи,
запрет исполнения по закрытию сигнальной свечи (N/A live-контрагент),
частичные исполнения NOT SUPPORTED, UNCERTAIN-состояния N/A.

### 3.2 Live-бот

| Параметр | Значение | Потребление | Движок? |
|---|---|---|---|
| COMMISSION_MODE | "TRADER" | config.py:60 — выбор тарифа импорт-времени | нет |
| COMMISSION_PER_SIDE | 0.0005 | main.py:2470,2950 (модельная комиссия отчётности), risk_manager.py:125 (фрикшн), execution.py:875 (break-even расчёт) | нет (движок: commission_rate EngineConfig) |
| SLIPPAGE_PERCENT | 0.0002 | risk_manager.py:125, execution.py:875 — ТОЛЬКО оценка фрикшна; к реальным заявкам не применяется | нет (движок: slippage_rate EngineConfig, adverse-only) |
| POSITION_QUANTITY_IS_LOTS | True | активных потребителей нет | нет |

### 3.3 Различия исторической модели и работающего бота (обязательное указание ТЗ G.1 §4.D)

1. **Момент**: live — рыночный ордер сразу после сигнала (цена ≈ момент
   решения, внутрисвечная точка недетерминирована); движок — строго
   open(i+1) (execution.py:9–27).
2. **Проскальзывание**: live — реальное рыночное (SLIPPAGE_PERCENT
   используется лишь как оценка в сайзинге); движок — детерминированная
   adverse-only модель, ограниченная диапазоном свечи, с раздельным
   учётом улучшения цены (E.1 Correction 2).
3. **Стоп-геометрия**: live — ATR-стоп с кэпом + TP=SL×2; движок —
   фиксированные доли входа (stop_loss_fraction/take_profit_fraction).
4. **Внутрисвечная неоднозначность SL/TP**: live — реальный порядок;
   движок — консервативно СТОП первым + флаг.
5. **Частичные исполнения**: live — поддерживаются SDK; движок — полные
   исполнения.
6. **Скрытое изменение риск-параметров**: live — config-константы без
   tamper-механизма; движок — config_hash + policy_hash integrity
   (строже live).

Все шесть — принятый дизайн Stage E/E.1/E.1-коррекций, зафиксированы
Stage F (DIVERGENCE-DOCUMENTED/PARTIAL/NOT SUPPORTED/N/A); устранение
требовало бы изменения принятых этапов — ЗАПРЕЩЕНО. Для Stage G.1
следствие: профиль переключает ПАРАМЕТРЫ издержек/уровней, но НЕ модель
исполнения; результаты профилей в движке сопоставимы между собой и НЕ
эквивалентны live-поведению бота (разделение контуров, ТЗ G.1 §10).

## 4. Сводное покрытие по трём группам

| Группа | Параметры движка (с потребителем) | Покрыто Stage G | Live-only | Не покрыто с причиной |
|---|---|---|---|---|
| EXIT | 2 | 2 (100%) | 10 | live-10: нет потребителя в движке (RUNTIME_ONLY); ATR/BE/trail механики — NOT SUPPORTED движком |
| RISK | 2 (+4 run-setup параметра сайзинга) | 2+4 (100% переключаемых Stage D) | 4 | live-4: RUNTIME_ONLY; MAX_TOTAL_EXPOSURE и MAX_TRADES_PER_DAY — NOT SUPPORTED движком |
| EXECUTION | 2 | 2 (100%) | 4 | live-4: RUNTIME_ONLY; модельные различия — не параметры |

Главный пробел групп Exit/Risk/Execution — НЕ отсутствие параметров в
схеме Stage G, а (а) отсутствие ЕДИНОЙ точки применения профиля
вместе с входом (см. ENTRY_PARAMETER_AUDIT.md) и (б) live-параметры без
исторического потребителя, включение которых в профиль запрещено
принципом «нет потребителя — нет параметра» (ТЗ G.1 §12).

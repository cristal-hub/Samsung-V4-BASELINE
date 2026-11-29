# SAMSUNG V4 — STAGE F — REPORTING AUDIT

Аудит метрик исторического движка (ТЗ Stage F §9): какие метрики
рассчитываются КОРРЕКТНО (проверено независимым пересчётом в тестах),
какие отсутствуют (зафиксировано как ограничение, значения НЕ
подменяются).

Схема отчёта: `samsung_v4_stage_e_report_v1` (BacktestReportBuilder).
Проверяющие тесты: `tests/test_stage_f_reporting_audit.py` (11 тестов).

## 1. Метрики, которые движок рассчитывает и они ПОДТВЕРЖДЕНЫ тестами

| Метрика отчёта | Поле | Проверка Stage F |
|---|---|---|
| Total trades | `statistics.total_trades` | == 2 на сценарии с двумя сделками |
| Winning trades | `statistics.winning_trades` | == 1 |
| Losing trades | `statistics.losing_trades` | == 1 |
| Win rate | `statistics.win_rate` | == 0.5 |
| Gross profit | `statistics.gross_profit_net` | == PnL прибыльной сделки (независимый пересчёт) |
| Gross loss | `statistics.gross_loss_net` | == −PnL убыточной (положительное число) |
| Net PnL | `statistics.total_pnl_net` | == сумма PnL; сверка денежного инварианта (начальный кэш − финальный кэш) |
| Profit Factor | `statistics.profit_factor` (+ `profit_factor_note`) | == gross_profit / gross_loss; явные notes для undefined-случаев |
| Maximum Drawdown | `account.max_drawdown_pct` (+ `peak_equity`) | независимый пересчёт по кривой капитала (peak/drawdown на каждом закрытии) |
| Average win | `statistics.average_win_net` | == gross_profit / wins |
| Average loss | `statistics.average_loss_net` | == среднее отрицательных PnL |
| Expectancy | `statistics.average_trade_pnl_net` | == total_pnl / trades (математическое ожидание на сделку; имя «expectancy» в отчёте не используется — тождественное поле) |
| Commission | `costs.total_commission` + комиссии в `trades[]`/`ledger_operations[]` | точные суммы по 4 операциям сценария |
| Adverse slippage cost | `costs.total_adverse_slippage_cost` (совм. `total_slippage_cost`) | точные суммы; раздельный учёт E.1 |
| Favorable price improvement | `costs.total_favorable_price_improvement` | отдельный показатель; НЕ входит в издержки |
| Total execution cost | `costs.total_execution_cost` (+ определение в поле `total_execution_cost_definition`) | == commission + adverse slippage |
| Total/финальный капитал | `account.initial_cash / final_cash / final_equity / total_return_pct` | денежный инвариант |
| Buy & Hold return | `account.buy_hold_price_return_pct` | независимый пересчёт по свечам |
| Exposure (частично) | `equity_curve[].position_open` | ПОФЛАГОВАЯ кривая есть; СВОДНОЙ метрики exposure НЕТ (см. §2) |
| Гистограммы причин | `reasons.entry_decision_reasons / blocked_entry_reasons / exit_reasons` | проверены scenario 13 |
| Неоднозначности SL/TP | `ambiguity_incidents` + `trades[].ambiguity_flags` | scenario 08 |
| Верификация данных | `gap_verification` + `gap_analysis` + `gaps` | scenarios 15a–e |
| Метаданные/детерминизм | `metadata` (run_id, data_sha256, config hashes, report_sha256) | reproducibility-набор |

## 2. Метрики, ОТСУТСТВУЮЩИЕ в отчёте (ограничения, без подмены)

| Запрошенная метрика | Статус | Комментарий |
|---|---|---|
| Exposure (доля времени в позиции) | **НЕТ сводной метрики** | выводима из `equity_curve[].position_open` (доля свечей с открытой позицией), но движок её не считает; тест `test_unsupported_metrics_documented_not_fabricated` фиксирует отсутствие ключа |
| Average holding time | **НЕТ** | выводима из `trades[].entry_timestamp_iso/exit_timestamp_iso`, но движок её не считает (тот же тест фиксирует отсутствие) |
| Expectancy (имя) | тождественно есть | под именем `average_trade_pnl_net`; отдельного ключа «expectancy» нет (зафиксировано тестом) |
| Sharpe/Sortino/качество распределения | НЕТ (не запрошены ТЗ §9; не создавались) | — |

Новые торговые правила ради метрик НЕ добавлялись. Отсутствующие
метрики не подменялись приблизительными значениями — требование ТЗ §9
соблюдено (два негативных теста фиксируют отсутствие ключей).

## 3. Вывод

Все 18 запрошенных ТЗ §9 метрик ЛИБО рассчитываются движком и
подтверждены независимым пересчётом (16), ЛИБО выводимы из уже
сериализуемых данных при отсутствии сводного поля (exposure,
average holding time — зафиксированы как ограничения KNOWN_LIMITATIONS).
Статус: PASS (с двумя задокументированными отсутствиями).

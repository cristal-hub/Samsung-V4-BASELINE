# SAMSUNG V4 — STAGE G — PARITY REPORT

Критическая проверка паритета (ТЗ Stage G §10): профиль с исходными
значениями (BASELINE) даёт ТОЧНО те же результаты, что и исходная
конфигурация. Все проверки выполнены реальными прогонами принятой
композиции Stage E (EventEngine → RiskIntegration → Stage D →
Execution → Ledger → Report), офлайн, детерминированно.

## 1. Механика паритета

Паритет достигается КОНСТРУКЦИЕЙ, а не настройкой: resolved-снимок
BASELINE строит EngineConfig ТОЛЬКО через принятый конструктор
(исторический), поэтому невозможно расхождение в правилах Stage E.
Тесты дополнительно фиксируют побитовые совпадения на контрольных
сценариях — защита от деградации в будущем.

Ключевые инварианты (проверяются при КАЖДОМ разрешении резолвером):
* `resolved_config_hash == ResolvedProfile.to_engine_config()
  .config_sha256()` — fingerprint снимка совпадает с fingerprint'ом
  ПРИНЯТОЙ конфигурации;
* `BASELINE.resolved_config_hash == make_engine_config()
  .config_sha256()` — baseline неотличим от исходной конфигурации
  (tests/test_stage_g_parity.py::
  test_profile_mechanism_no_impact_on_accepted_suite_config).

## 2. Проверки §10 — фактические результаты

| Требование §10 | Тест | Результат |
|---|---|---|
| одинаковые результаты контрольных сценариев (report_sha256) | test_parity_report_sha256_identical[entry_only/sl_exit/tp_exit/gap_through_stop/no_signal] | ПОЛНЫЕ отчёты побитово идентичны (report == report, не только хеш) |
| одинаковые сигналы и решения Entry/Exit | test_parity_signals_and_decisions_identical | полные события журнала идентичны (repr-равенство всех событий) |
| одинаковый Risk sizing | test_parity_risk_sizing_identical | quantity/lot_count/risk_policy_hash/sizing_reason_code/stop_price/notional идентичны; SIZED_LONG |
| одинаковые параметры исполнения | test_parity_execution_parameters_identical (sl_exit, gap) | entry/exit exec/commission/slippage/pnl_gross/pnl_net побитово равны |
| TP-сценарий (TP=None — ЯВНОЕ отключение) | test_parity_tp_exit_identical | report_sha256 идентичен |
| отсутствие сигнала | test_parity_no_signal_scenario_identical | report_sha256 идентичен; входов нет |
| литеральные значения принятого сценария Stage F (§5 ТЗ: exec=100.05, qty=450, 45 лотов, стоп 98.049, исполнение на open(1)) | test_stage_f_scenario_01_literals_via_profile_path | ВСЕ литеральные значения воспроизведены через профильный путь |
| отсутствие влияния профиля на исторические результаты при исходных значениях | test_profile_mechanism_no_impact_on_accepted_suite_config | config_sha256 исходной конфигурации == baseline-профиля; поля совпадают по одному |
| отсутствие изменений торговой логики | test_strategy_profiles_module_has_no_trading_logic | скан токенов: модуль профилей не содержит Entry/Exit правил, индикаторов, сетевых/брокерских вызовов, FORCE_TRADE; торговые объекты не создаются |
| SHORT остаётся неподдерживаемым через профили | test_profiles_cannot_enable_short | движок wired TradeSide.LONG (единственная точка сайзинга); SUPPORTED_TRADE_SIDES == (LONG,); в схеме профилей нет параметров стороны/направления |
| профильный путь возвращает ТОЧНО принятый тип | test_resolver_uses_only_accepted_engine_config_type | type(engine) is EngineConfig (без обёрток) |

## 3. Дополнительные гарантии неизменности результатов Stage A–F

* Полный набор тестов Stage A–F проходит БЕЗ изменений:
  canonical 1312 passed (1266 принятое + 46 Stage G), full 1832
  passed (1786 + 46) — на Python 3.12.16 и Python 3.11.6, 0 failed,
  0 skipped (см. TEST_RESULTS.txt и PYTEST_*_LOG.txt).
* No-test-loss: нормализованные ID тестов ДО (1786, принятое
  состояние Stage F) и ПОСЛЕ (1832): ПОТЕРЯНО 0, добавлено ровно 46
  новых Stage G.
* Модуль `strategy_profiles` аддитивен: 204 файла принятого
  состояния Stage A–F сверены SHA-256 — 0 изменений
  (NO_CHANGES_STAGE_A_F_PROOF.txt).

## 4. Вердикт

**PARITY: PASS.** Расхождений между профильным путём (BASELINE) и
исходной конфигурацией НЕ обнаружено ни в одном из проверенных
измерений §10. Исправления торговыми правилами не требовались и не
выполнялись — причина интеграции устойчива (единый принятый
конструктор EngineConfig + fingerprint-инвариант на каждом
разрешении).

# SAMSUNG V4 — STAGE F — HISTORICAL ENGINE INTEGRATION & PARITY VALIDATION

Этап проверки достоверности исследовательской инфраструктуры после
принятого Stage E.1: архитектурная интеграция исторического движка
проверена аудитом, соответствие торговой механике Samsung V4
зафиксировано Parity Matrix, детерминированные сценарии пройдены,
look-ahead audit блокирующих проблем не выявил, воспроизводимость
подтверждена, параметры стратегии инвентаризированы.

Редакция 2 — минимальные корректировки по итогам независимого
архитектурного аудита (см. «Изменения редакции 2» ниже); Stage F.1 не
создавался, этап не переписывался.

РЕЖИМ: READ-ONLY / RESEARCH ONLY / VIRTUAL EXECUTION ONLY.
Только исторические данные и виртуальная симуляция. Нет брокерских SDK,
сети (во время исполнения тестов), Telegram, Sandbox/LIVE, реальных и
тестовых ордеров, FORCE_TRADE. Stage A–D и принятые Stage E/E.1
не изменены (см. NO_CHANGES_ABCE1_PROOF: 199 файлов, 0 нарушений).

## Источники (зафиксировано при начале этапа)

* Основной репозиторий: https://github.com/cristal-hub/Samsung-V4-BASELINE
* Branch: `main`
* Актуальный HEAD = принятый Stage E.1:
  **b6bcc5bc1e49a753d5903884b3d446471d7073d0**
  (`git ls-remote` и локальный клон дают одинаковый SHA)
* Рабочее дерево прогона: `candidate/` HEAD-репозитория (не менялся с
  базового коммита 884cefd) + принятые пакеты этапов A–E.1;
  байт-в-байт совпадение зоны Stage E/E.1 с `Samsung_V4_STAGE_E1/candidate`
  HEAD-репозитория подтверждено манифестом (20/20 хешей), зона A–D —
  выборочной сверкой с пакетами этапов.
* MOEX Historical Lab (справочно, только чтение):
  https://github.com/cristal-hub/MOEX_HISTORICAL_LAB_2Y_test_repo
  @ dc9133485afdf377154aa9bdf4975161eb097541 — формат данных
  задокументирован (см. ARCHITECTURE_AUDIT §9); код лаборатории
  НЕ переносился, лаборатория НЕ изменялась.

## Состав поставки

```
Samsung_V4_STAGE_F/
├── README_STAGE_F.md                        ← этот файл
├── STAGE_F_ARCHITECTURE_AUDIT.md            ← инвентаризация и аудит архитектуры
├── STAGE_F_PARITY_MATRIX.md                 ← матрица соответствия механики (4 статуса)
├── STAGE_F_LOOKAHEAD_AUDIT.md               ← аудит look-ahead bias / data leakage
├── STAGE_F_PARAMETER_INVENTORY.md           ← карта параметров стратегии
├── STAGE_F_REPORTING_AUDIT.md               ← аудит метрик отчёта движка
├── STAGE_F_TEST_RESULTS.txt                 ← результаты pytest + no-test-loss + legacy
├── STAGE_F_PYTEST_CANONICAL_LOG.txt         ← РЕАЛЬНЫЙ полный вывод pytest (tests/)
├── STAGE_F_PYTEST_FULL_LOG.txt              ← РЕАЛЬНЫЙ полный вывод pytest (всё дерево)
├── STAGE_F_KNOWN_LIMITATIONS.md             ← известные ограничения
├── STAGE_F_NO_LIVE_NO_NETWORK_PROOF.txt     ← нет LIVE / сети / брокера
├── STAGE_F_NO_CHANGES_ABCE1_PROOF.txt       ← неизменность Stage A–E.1
├── STAGE_F_SHA256_MANIFEST.txt              ← SHA-256 manifest поставки
└── candidate/tests/                         ← полный набор НОВЫХ тестов Stage F
    ├── test_stage_f_parity_scenarios.py     24 теста (16 сценариев §5 ТЗ + фасад
    │                                         + 17a/17b/17c — отказ SHORT)
    ├── test_stage_f_lookahead_audit.py      10 тестов (§6 ТЗ)
    ├── test_stage_f_reproducibility.py       8 тестов (§7 ТЗ)
    └── test_stage_f_reporting_audit.py      11 тестов (§9 ТЗ)
```

Программная реализация сверх тестов НЕ требуется: исторический движок
уже интегрирован с принятыми контрактами V4 (Stage A/C/B/D) — см.
ARCHITECTURE_AUDIT §3. Дублирующих реализаций не создано.

## Изменения редакции 2 (корректировки архитектурного аудита)

1. **Parity Matrix**: статусы разделены на 4 категории — EXACT PARITY /
   PARTIAL PARITY / DIVERGENCE-DOCUMENTED / NOT SUPPORTED, N/A; механики,
   которые фактически различаются, больше не помечены точным PARITY
   (проскальзывание, SL/TP в одной свече, гэп-стоп, риск-модель);
   итоговый подсчёт исправлен: **14 EXACT / 3 PARTIAL / 4
   DIVERGENCE-DOCUMENTED / 4 NOT SUPPORTED / 2 N/A** (27 различных
   элементов механики; 28 строк матрицы, включая 1 перекрёстную ссылку).
   Семь пунктов аудита (момент исполнения, ATR-стоп,
   риск-модель, дневные лимиты, портфельная экспозиция, частичные
   исполнения, комиссии/проскальзывание) проверены индивидуально.
2. **Next-open**: все формулировки «консервативная модель» заменены —
   next-open это ДЕТЕРМИНИРОВАННАЯ ИССЛЕДОВАТЕЛЬСКАЯ модель исполнения,
   может дать как худший, так и лучший результат относительно
   фактического рыночного исполнения (KNOWN_LIMITATIONS §1). Модель
   Stage E не менялась — исправлена только документация.
3. **SHORT**: открытие SHORT явно задокументировано как NOT SUPPORTED
   (контракт Stage A не содержит направления; Stage D — UNSUPPORTED_SIDE;
   в движке нет кодового пути). Добавлены тесты 17a/17b/17c, подтверждающие
   отказ движка от SHORT-входа. Сценарий 02 (SELL без позиции) аннотирован:
   он НЕ является тестом открытия SHORT.
4. **Legacy-интеграция**: точное доказательство — тест Stage E
   `tests/test_stage_e_integration.py::
   test_legacy_samsung_v4_regression_config_backtest_deterministic`
   (реальная `LegacySamsungV4Strategy` — адаптер Stage A над
   оригинальным StrategyManager): 1 passed (3.12.16 и 3.11.6). Детали —
   TEST_RESULTS §LEGACY, ARCHITECTURE_AUDIT §3. Ранее указанное имя
   «legacy_regression_*» не существовало — исправлено.
5. **Полные pytest-логи**: добавлены STAGE_F_PYTEST_CANONICAL_LOG.txt и
   STAGE_F_PYTEST_FULL_LOG.txt — реальные полные выводы pytest (команды,
   версии, итоги, exit code) на двух интерпретаторах.
6. **Python 3.11.6**: совместимость ПРОВЕРЕНА ФАКТИЧЕСКИ — 3.11.6 собран
   из официального tarball, канонический 1266 passed и полный 1786
   passed, exit 0 (не декларация).
7. **FORCE_TRADE**: тема сокращена до краткой технической фиксации
   (KNOWN_LIMITATIONS §6, PARAMETER_INVENTORY §7); Stage F профиль
   config.py не использует; рекомендаций и архитектуры вокруг него нет.

## Как прогнать тесты (офлайн)

Требования: Python 3.11.6+ (проверены 3.11.6 и 3.12.16), pandas,
pandas-ta-classic (requirements.txt; нужна для 35 golden-тестов и 9
тестов screener/strategy — без неё они SKIP/FAIL по заложенной схеме).
Из каталога, содержащего `candidate/`:

```bash
cd <repo-root>/candidate
python -m pytest tests -q                 # канонический: 1266 passed
python -m pytest -q                       # полный:      1786 passed

# Новые тесты Stage F:
python -m pytest tests/test_stage_f_parity_scenarios.py -q    # 24 passed
python -m pytest tests/test_stage_f_lookahead_audit.py -q     # 10 passed
python -m pytest tests/test_stage_f_reproducibility.py -q     # 8 passed
python -m pytest tests/test_stage_f_reporting_audit.py -q     # 11 passed

# Доказательство интеграции legacy-стратегии (Stage E):
python -m pytest tests/test_stage_e_integration.py::test_legacy_samsung_v4_regression_config_backtest_deterministic -v
```

Полные verbose-выводы с командами, версиями и exit code — в
STAGE_F_PYTEST_CANONICAL_LOG.txt / STAGE_F_PYTEST_FULL_LOG.txt.

## Критерии приёмки Stage F — статус

* [x] Historical Engine корректно интегрирован (использует ПРИНЯТЫЕ
      контракты Stage A/C/B/D как есть; препятствий не обнаружено)
* [x] Parity Matrix заполнена по всем критическим элементам
      (entry / execution / SL-TP / position / risk) с разделением
      статусов: 14 EXACT PARITY / 3 PARTIAL PARITY / 4
      DIVERGENCE-DOCUMENTED / 4 NOT SUPPORTED / 2 N/A; ложных
      утверждений о полном соответствии нет — PARITY_MATRIX
* [x] Next-open корректно описан как отдельная детерминированная
      исследовательская модель (может дать и худший, и лучший результат
      относительно фактического рыночного исполнения) — KNOWN_LIMITATIONS §1
* [x] Детерминированные тесты проходят: 53/53, все 16 обязательных
      сценариев §5 ТЗ зафиксированы литеральными ожиданиями
* [x] Look-ahead audit не выявляет блокирующих проблем (10 тестов)
* [x] Повторные запуски дают одинаковые результаты (report_sha256,
      run_id, порядок событий, идентификаторы сделок)
* [x] SHORT явно NOT SUPPORTED и отказ движка подтверждён тестами
      17a/17b/17c; SELL без позиции (сценарий 02) не засчитывается как
      SHORT-тест
* [x] Legacy StrategyManager integration подтверждена ТОЧНЫМ тестом
      Stage E test_legacy_samsung_v4_regression_config_backtest_
      deterministic (1 passed; 3.12.16 и 3.11.6)
* [x] Параметры стратегии полностью инвентаризированы (ENTRY/EXIT/
      RISK/EXECUTION/глобальные/hardcoded) — PARAMETER_INVENTORY
* [x] Stage A–D не изменены (199 файлов, 0 нарушений)
* [x] Stage E и E.1 не изменены (тот же proof)
* [x] Нет сетевой зависимости в тестах
* [x] Нет Broker SDK
* [x] Нет LIVE ORDERS
* [x] Нет FORCE_TRADE (профиль config.py НЕ используется; параметры
      передаются явно через StrategyConfig Stage A)
* [x] Полные pytest-логи приложены (реальные выводы, 2 интерпретатора)
* [x] Python 3.11.6 проверен фактически: 1266/1786 passed, exit 0
* [x] SHA-256 manifest актуален

Главный вывод Stage F: архитектурная ГОТОВНОСТЬ подтверждена, но
«доказанная корректность исторического тестирования» ограничена
задокументированными расхождениями модели с live-механикой
(next-open vs немедленный рынок, фиксированный стоп vs ATR-стоп,
NOT SUPPORTED: SHORT, частичные исполнения, дневные лимиты сделок,
портфельная экспозиция) — см. PARITY_MATRIX и KNOWN_LIMITATIONS.
Next-open — детерминированная исследовательская модель исполнения; она
не является консервативной и может дать как худший, так и лучший
результат относительно фактического рыночного исполнения.
Статус: **PASS (с документированными ограничениями)**.

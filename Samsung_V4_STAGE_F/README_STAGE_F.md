# SAMSUNG V4 — STAGE F — HISTORICAL ENGINE INTEGRATION & PARITY VALIDATION

Этап проверки достоверности исследовательской инфраструктуры после
принятого Stage E.1: архитектурная интеграция исторического движка
проверена аудитом, соответствие торговой механике Samsung V4
зафиксировано Parity Matrix, детерминированные сценарии пройдены,
look-ahead audit блокирующих проблем не выявил, воспроизводимость
подтверждена, параметры стратегии инвентаризированы.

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
├── STAGE_F_PARITY_MATRIX.md                 ← матрица соответствия механики
├── STAGE_F_LOOKAHEAD_AUDIT.md               ← аудит look-ahead bias / data leakage
├── STAGE_F_PARAMETER_INVENTORY.md           ← карта параметров стратегии
├── STAGE_F_REPORTING_AUDIT.md               ← аудит метрик отчёта движка
├── STAGE_F_TEST_RESULTS.txt                 ← результаты pytest + no-test-loss
├── STAGE_F_KNOWN_LIMITATIONS.md             ← известные ограничения
├── STAGE_F_NO_LIVE_NO_NETWORK_PROOF.txt     ← нет LIVE / сети / брокера
├── STAGE_F_NO_CHANGES_ABCE1_PROOF.txt       ← неизменность Stage A–E.1
├── STAGE_F_SHA256_MANIFEST.txt              ← SHA-256 manifest поставки
└── candidate/tests/                         ← полный набор НОВЫХ тестов Stage F
    ├── test_stage_f_parity_scenarios.py     21 тест  (16 сценариев §5 ТЗ + фасад)
    ├── test_stage_f_lookahead_audit.py      10 тестов (§6 ТЗ)
    ├── test_stage_f_reproducibility.py       8 тестов (§7 ТЗ)
    └── test_stage_f_reporting_audit.py      11 тестов (§9 ТЗ)
```

Программная реализация сверх тестов НЕ требуется: исторический движок
уже интегрирован с принятыми контрактами V4 (Stage A/C/B/D) — см.
ARCHITECTURE_AUDIT §3. Дублирующих реализаций не создано.

## Как прогнать тесты (офлайн)

Требования: Python 3.12+, pandas, pandas-ta-classic (requirements.txt;
нужна для 35 golden-тестов и 9 тестов screener/strategy — без неё они
SKIP/FAIL по заложенной схеме). Из каталога, содержащего `candidate/`:

```bash
cd <repo-root>/candidate
python -m pytest tests -q                 # канонический: 1263 passed
python -m pytest -q                       # полный:      1783 passed

# Новые тесты Stage F:
python -m pytest tests/test_stage_f_parity_scenarios.py -q    # 21 passed
python -m pytest tests/test_stage_f_lookahead_audit.py -q     # 10 passed
python -m pytest tests/test_stage_f_reproducibility.py -q     # 8 passed
python -m pytest tests/test_stage_f_reporting_audit.py -q     # 11 passed
```

## Критерии приёмки Stage F — статус

* [x] Historical Engine корректно интегрирован (использует ПРИНЯТЫЕ
      контракты Stage A/C/B/D как есть; препятствий не обнаружено)
* [x] Parity Matrix заполнена по всем критическим элементам
      (entry / execution / SL-TP / position / risk) — PARITY_MATRIX
* [x] Детерминированные тесты проходят: 50/50, все 16 обязательных
      сценариев §5 ТЗ зафиксированы литеральными ожиданиями
* [x] Look-ahead audit не выявляет блокирующих проблем (10 тестов)
* [x] Повторные запуски дают одинаковые результаты (report_sha256,
      run_id, порядок событий, идентификаторы сделок)
* [x] Параметры стратегии полностью инвентаризированы (ENTRY/EXIT/
      RISK/EXECUTION/глобальные/hardcoded) — PARAMETER_INVENTORY
* [x] Stage A–D не изменены (199 файлов, 0 нарушений)
* [x] Stage E и E.1 не изменены (тот же proof)
* [x] Нет сетевой зависимости в тестах
* [x] Нет Broker SDK
* [x] Нет LIVE ORDERS
* [x] Нет FORCE_TRADE (профиль config.py НЕ используется; параметры
      передаются явно через StrategyConfig Stage A)
* [x] SHA-256 manifest актуален
* [x] Полные pytest logs предоставлены (полный verbose-лог в отчёте)

Главный вывод Stage F: архитектурная ГОТОВНОСТЬ подтверждена, но
«доказанная корректность исторического тестирования» ограничена
задокументированными расхождениями модели с live-механикой
(next-open vs немедленный рынок, фиксированный стоп vs ATR-стоп,
отсутствие дневных лимитов сделок в движке) — см. PARITY_MATRIX и
KNOWN_LIMITATIONS. Статус: **PASS (с документированными ограничениями)**.

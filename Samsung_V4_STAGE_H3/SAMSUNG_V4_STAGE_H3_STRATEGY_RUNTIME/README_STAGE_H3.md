# SAMSUNG V4 — STAGE H.3 (корректировки H.3.1: точечные исправления +
# финальная корректировка контракта журнала) — README
# STRATEGY RUNTIME
## Stateful, Isolated, Deterministic Strategy Execution Core

Реализация универсального Strategy Runtime (ТЗ Stage H.3): механизм
исполнения стратегических определений с управлением жизненным циклом и
ИЗОЛИРОВАННЫМ состоянием экземпляров.

Статус: РЕАЛИЗОВАНО И ПРОТЕСТИРОВАНО — 150 тестов H.3 (включая 46
новых/расширенных тестов точечных корректировок H.3.1 и 4 теста
финальной корректировки контракта журнала), все зелёные на Python
3.11.6 и 3.12.16; полная регрессия принятой базы (H.2: 159 passed +
1 skipped, H.2.1: 58 passed, H.2.1.1: 30 passed) зелёная без изменений;
файлы предыдущих этапов не изменены (SHA-256 до/после — ноль
расхождений).

## H.3.1 — точечные корректировки перед приёмкой (этот пакет)

База корректировок: исходный H.3 commit `bd6cd3b74e61382cfb2e6247a3d120a2f555c0e4`;
принятая база H.2 — `4df57c1b0e5f3d2f126aa4f35f2826d93f0153bb` (НЕ изменена).
Полный отчёт — TARGETED_CORRECTIONS_REPORT.md. Кратко:

1. **Snapshot lifecycle validation** [ТЗ п. 1]: restore_snapshot строго
   валидирует lifecycle_status snapshot; допустимы статусы-источники
   INITIALIZED/ACTIVE/PAUSED; FAILED/COMPLETED — терминальные, их
   восстановление (продолжение исполнения в обход) запрещено;
   RESET/CREATED — запрещены (восстанавливать нечего/снимок невозможен);
   цель restore — только заранее подготовленный INITIALIZED; lifecycle
   экземпляра restore НЕ изменяет (никаких неявных переходов);
   штатное восстановление ACTIVE snapshot сохранено.
2. **Strengthened RuntimeState integrity** [ТЗ п. 2]: обязательные
   состояния ВСЕХ stateful-блоков (состав = Definition + зарегистрированные
   реализации); неизвестные block states и состояния stateless-блоков
   отклоняются; все обязательные поля snapshot проверяются на наличие;
   согласованность events_processed / processed_event_ids / last_event;
   дубликаты event_id отклоняются ДО frozenset; типы и диапазоны всех
   полей; любое нарушение — контролируемый StateIntegrityError, никогда
   KeyError/TypeError.
3. **RuntimeEvent привязан к execution_run_id** [ТЗ п. 3]: событие несёт
   явную проверяемую привязку execution_run_id (source сохранён как
   отдельная identity источника данных); событие одного прогона не
   принимается экземпляром другого прогона даже при совпадающем
   instrument_id (новая ошибка ExecutionRunMismatch); отказ не меняет
   state/trace/state_version.
4. **RESET_REQUESTED semantics** [ТЗ п. 4]: формально определён поток
   событий (stream_epoch, поле события и поля состояния
   event_stream_epoch); каждый сброс (API или событие) начинает НОВЫЙ
   поток (epoch+1), курсор перезапускается с 1; повторная доставка того
   же RESET_REQUESTED отклоняется (жизненным циклом или по epoch);
   неоднозначность «старой»/«новой» последовательности исключена;
   детерминизм сохранён (epoch — детерминированная функция сбросов).
5. **Формат**: schema состояния/snapshot подняты до v2 (добавлено
   обязательное поле event_stream_epoch); автоматической миграции v1->v2
   нет (fail-closed, StateVersionMismatch).
6. **Финальная корректировка контракта журнала** [ТЗ «H.3.1 — FINAL
   TRACE CONTRACT CORRECTION»]: execution_trace() — append-only журнал
   ВЕСЬ срок жизни объекта; API reset() и RESET_REQUESTED ДОБАВЛЯЮТ
   запись о сбросе В КОНЕЦ журнала (история ранее успешно обработанных
   событий сохраняется, запись сброса — последняя); initialize() и
   restore журнал не очищают; кортеж и каждая запись глубоко заморожены
   (deep_freeze) — повторное получение журнала и ранее выданные
   представления не позволяют изменить внутренний журнал; replay
   детерминирован вместе с записями сброса. Полный отчёт —
   FINAL_TRACE_CORRECTION_REPORT.md.

Ограничения этапа соблюдены полностью: READ ONLY BASELINE; ни одного
изменения H.1, H.1.1, H.2, H.2.1, H.2.1.1, G.2 и Stage E; ни сети, ни
брокера, ни ордеров, ни LIVE-исполнения, ни оптимизации параметров; ни
одного упоминания FORCE_TRADE (запрет H.2.1.1 сохраняется).

## 0. Якоря этапа (ТЗ H.3 §0)

| Объект | Значение |
|---|---|
| Репозиторий | `cristal-hub/Samsung-V4-BASELINE`, ветка `main` |
| Интегрированная база | папка `Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED` |
| Integration commit | `4df57c1b0e5f3d2f126aa4f35f2826d93f0153bb` |
| Независимая проверка базы владельцем | H.2: 159+1; H.2.1: 58; H.2.1.1: 30; 6 файлов SHA-256 верифицированы |
| Строка anchor-таблицы H.3 | `repo_head_after_stage_h2_integrated_verified  4df57c1b0e5f3d2f126aa4f35f2826d93f0153bb` (ровно одна новая строка, существующие SHA не изменены — правило §5 BASELINE_AND_G2_ANCHOR_CORRECTION.md) |

SHA-256 шести интегрированных файлов базы, проверены перед началом
работ (реконструкция базы по manifest H.2.1 + H.2.1.1, побитово):

```
35e7a28e627906fbeb81bfeba705f6272961ed0484c4df3ea0ae2f9a5cd38e0b  validators/immutability.py
527af8e38f613664f4d450880e2e8092486759199494224b24e895bd04bd94f6  strategy_passports/builder.py
d89f4dac1a711b96410a8868a524a2a08264509c85a31efeabfedf0b281ca487  parameter_profiles/model.py
25daf638a0e5b3339ccb588ecd15f2ad24c660420b31f553f842e598384017f5  block_registry/model.py
d67f49a4efa361e5e2579af4729f618563629f7b54a7943ff37553e134fd391f  active_selection/model.py
41da257508c9867862f36947e54f93f9d095202a768cd3250cb3222020871090  strategy_definitions/model.py
```

## 1. Что реализовано (и что — сознательно нет)

| Компонент | Статус | Где |
|---|---|---|
| Runtime Instance Identity (8 иммутабельных полей + lifecycle_status/state_version) | РЕАЛИЗОВАН | `strategy_runtime/identity.py` |
| Явная FSM жизненного цикла (7 статусов, 15 переходов, fail-closed) | РЕАЛИЗОВАНА | `strategy_runtime/lifecycle.py` |
| Контракт нормализованных событий (5 типов, строгие payload-схемы) | РЕАЛИЗОВАН | `strategy_runtime/events.py` |
| Иммутабельное состояние + state_version + read-only snapshot + restore | РЕАЛИЗОВАНО | `strategy_runtime/state.py`, `instance.py` |
| Executive Block Registry (реализации ≠ спецификации; SPECIFIED ONLY сохранены) | РЕАЛИЗОВАН | `strategy_runtime/blocks.py` |
| Транзакционная обработка событий (дедуп, порядок, время, инструмент) | РЕАЛИЗОВАНА | `strategy_runtime/instance.py` |
| Runtime Manager (регистрация, поиск, конфликты identity, изолированный reset) | РЕАЛИЗОВАН | `strategy_runtime/manager.py` |
| Минимальный persistence-адаптер snapshot (write-once, content_sha256) | РЕАЛИЗОВАН | `strategy_runtime/persistence.py` |
| 3 нейтральных технических тестовых блока + fixture-каталог | РЕАЛИЗОВАНО | `runtime_test_blocks/` |
| Контракты Definition/Profile/Passport/Registry | ПРИНЯТЫ ИЗ H.2 (без дублирования) | импорт из интегрированной базы |
| Historical Research Engine, Scanner, Analyzer, Selector, Context, Portfolio, Exit Engine | НЕ РЕАЛИЗОВАНО (запрещено ТЗ §14) | — |
| Брокерские адаптеры, ордера, LIVE, реальные деньги | НЕ РЕАЛИЗОВАНО (запрещено) | — |
| Исполнение 31 SPECIFIED ONLY блока | НЕ РЕАЛИЗОВАНО (запрещено; проверено тестами) | — |

## 2. Структура поставки

```
Samsung_V4_STAGE_H3/SAMSUNG_V4_STAGE_H3_STRATEGY_RUNTIME/
├── README_STAGE_H3.md                        (этот файл)
├── ARCHITECTURE_REPORT.md                    (ТЗ §18.5)
├── RUNTIME_API_SPECIFICATION.md              (ТЗ §18.6)
├── STATE_AND_LIFECYCLE_SPECIFICATION.md      (ТЗ §18.7)
├── EVENT_PROCESSING_SPECIFICATION.md         (ТЗ §18.8)
├── ISOLATION_AND_DETERMINISM_TEST_REPORT.md  (ТЗ §18.9)
├── SAFETY_REPORT.md                          (ТЗ §18.10)
├── COMPATIBILITY_REPORT.md                   (ТЗ §18.11)
├── PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt   (ТЗ §18.13)
├── TEST_RUN_INSTRUCTIONS.md                  (ТЗ §18.14)
├── SHA256_MANIFEST.txt                       (ТЗ §18.12, пересчитан)
├── TARGETED_CORRECTIONS_REPORT.md            (отчёт о точечных изменениях H.3.1)
├── FINAL_TRACE_CORRECTION_REPORT.md          (отчёт о финальной корректировке журнала H.3.1)
├── TEST_RESULTS_H3_CORRECTIONS.txt           (полные результаты прогонов)
├── TEST_RESULTS_H3_1_FINAL_TRACE.txt         (полные результаты прогонов после финальной корректировки)
├── strategy_runtime/                         (исходный код Runtime)
│   ├── __init__.py, errors.py, identity.py, lifecycle.py,
│   ├── events.py, state.py, blocks.py, instance.py,
│   └── manager.py, persistence.py
├── runtime_test_blocks/                      (технические тестовые блоки)
│   ├── __init__.py, technical.py
│   └── data/runtime_test_fixture_catalog_v1.json
└── tests/                                    (150 тестов H.3)
    ├── conftest.py (fail-closed гейт интеграции), h3_test_fixtures.py,
    ├── tests_helpers.py,
    ├── test_a_identity.py, test_b_lifecycle.py, test_c_events.py,
    ├── test_d_state.py, test_e_registry.py, test_f_isolation.py,
    ├── test_g_determinism.py, test_h_safety.py, test_i_compat.py
```

## 3. Как это работает (кратко)

1. Владелец готовит принятые артефакты H.2: DefinitionDocument,
   ParameterProfile, StrategyPassport, BlockRegistry (спецификации).
2. Исполнительные реализации блоков регистрируются ЯВНО в
   ExecutiveBlockRegistry (каждая — под конкретный
   (block_id, block_version), с проверкой совместимости со
   спецификацией; SPECIFIED ONLY блоки реализаций не получают).
3. `RuntimeManager.create_instance(...)` проверяет паспорт
   (verify_passport H.2), профиль (validate_profile H.2), исполнимость
   КАЖДОГО блока definition и уникальность identity, после чего
   создаёт RuntimeInstance в статусе CREATED.
4. `initialize()` создаёт свежее состояние (state_version=1,
   event_stream_epoch=1); `start()` разрешает обработку событий (ACTIVE).
5. `process_event(event)` — детерминированная ТРАНЗАКЦИЯ: проверки
   (инструмент, [H.3.1] execution_run, [H.3.1] текущий поток stream_epoch,
   дедуп event_id, непрерывность sequence_number, монотонность
   event_time, payload-схема) -> исполнение ВСЕХ блоков -> сборка
   НОВОГО иммутабельного состояния -> фиксация. Любая ошибка оставляет
   состояние ровно прежним.
6. `snapshot()` отдаёт read-only замороженный конверт со штампом
   content_sha256; восстановление — только в подготовленный
   (INITIALIZED) экземпляр с ТОЙ ЖЕ identity, из совместимого/целостного
   snapshot ДОПУСТИМОГО статуса ([H.3.1] FAILED/COMPLETED не
   восстанавливаются); lifecycle экземпляра не меняется.
7. RESET (API или событие RESET_REQUESTED) пересоздаёт состояние,
   продолжая state_version монотонно и [H.3.1] начиная НОВЫЙ поток
   событий (event_stream_epoch + 1; последовательность — с 1); запись
   о сбросе ДОБАВЛЯЕТСЯ В КОНЕЦ append-only журнала (история обработанных
   событий сохраняется — финальная корректировка H.3.1).

## 4. Главные гарантии (проверены тестами)

* Изоляция состояния по (instrument_id, execution_run_id) —
  ФАКТИЧЕСКОЕ поведение при чередующихся событиях, не «разные объекты»
  (test_f_isolation.py).
* Детерминизм: одинаковые входы -> побитово одинаковые состояние,
  результаты, execution trace; случайно сгенерированный
  runtime_instance_id не влияет на вычисление (test_g_determinism.py).
* Fail-closed: каждая контролируемая ошибка не меняет состояние;
  нарушение целостности переводит экземпляр в FAILED навсегда (до
  явного reset) (test_h_safety.py).
* SPECIFIED ONLY не исполняются: канонический user_trend_example с 5
  реальными блоками отклоняется UnsupportedBlock (test_e_registry.py).

## 5. Инструкция запуска

См. TEST_RUN_INSTRUCTIONS.md (раскладка репозитория, команды pytest
для Python 3.11.6 и 3.12, полная регрессия предыдущих этапов).

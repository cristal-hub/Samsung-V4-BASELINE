# SAMSUNG V4 — STAGE H.3.1 — TARGETED CORRECTIONS REPORT
# Отчёт о точечных изменениях перед приёмкой (ТЗ «H.3 — TARGETED
# CORRECTIONS BEFORE ACCEPTANCE»)

## 0. Идентификация

| Объект | Значение |
|---|---|
| Корректируемая поставка | H.3 Strategy Runtime, commit `bd6cd3b74e61382cfb2e6247a3d120a2f555c0e4` |
| Принятая база | `Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED`, integration commit `4df57c1b0e5f3d2f126aa4f35f2826d93f0153bb` — **НЕ изменена** (доказательство — PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt) |
| Характер работ | ТОЛЬКО точечные исправления H.3 + необходимые тесты/документация; не новый этап, не перепроектирование Runtime |
| Результат | 146 тестов H.3 (было 100) — зелёные на Python 3.11.6 и 3.12.16; регрессия базы без изменений (159+1 / 58 / 30 на обоих интерпретаторах) |

## 1. Перечень изменённых файлов (точечность изменений)

Против pristine-поставки bd6cd3b: **22 файла изменены, 0 удалены,
0 «посторонних» добавлений** (добавлены только 2 требуемых ТЗ отчёта и
пересчитаны 2 файла-доказательства):

* Исходный код Runtime (6): `strategy_runtime/{__init__,errors,events,
  instance,lifecycle,state}.py` — `manager.py`, `blocks.py`,
  `identity.py`, `persistence.py` НЕ изменялись (логика не менялась).
* Технические блоки: НЕ изменялись (`runtime_test_blocks/*` — 0 правок).
* Тесты (7): `tests/{tests_helpers,test_b_lifecycle,test_c_events,
  test_d_state,test_f_isolation,test_g_determinism,test_h_safety}.py` —
  `conftest.py`, `h3_test_fixtures.py`, `test_a_identity.py`,
  `test_e_registry.py`, `test_i_compat.py` НЕ изменялись.
* Документация (9) + отчёты (2) + `SHA256_MANIFEST.txt` (пересчитан).

## 2. Пункт 1 ТЗ — Snapshot lifecycle validation (restore_snapshot)

**Проблема**: `lifecycle_status` присутствовал в snapshot, но не
использовался при восстановлении; restore в RESET был разрешён, хотя
единственный выход из RESET — `initialize()`, который отбросил бы
восстановленное состояние (некогерентная операция); статус источника
FAILED/COMPLETED ничем не отличался от ACTIVE.

**Решение** (`strategy_runtime/instance.py`, `lifecycle.py`, `state.py`):

| Требование ТЗ | Реализация |
|---|---|
| Строго валидировать lifecycle_status | `state.validate_snapshot_envelope`: значение обязано быть строкой из модели жизненного цикла — неизвестное значение → `StateIntegrityError`; затем политика в `instance.restore_snapshot` |
| Допустимые статусы snapshot для восстановления (документированы) | Константы `lifecycle.py`: `RESTORE_TARGET_STATUS = INITIALIZED`; `SNAPSHOT_STATUSES_RESTORE_ALLOWED = (INITIALIZED, ACTIVE, PAUSED)`; `SNAPSHOT_STATUSES_RESTORE_FORBIDDEN = {FAILED, COMPLETED, RESET, CREATED}` с обоснованием каждого запрета (§1.5 STATE_AND_LIFECYCLE_SPECIFICATION) |
| FAILED snapshot не позволяет продолжить исполнение в обход FAILED | restore FAILED-снимка → `InvalidLifecycleTransition` с явным обоснованием; негативный тест требует последующего запуска: экземпляр продолжает работу на СОБСТВЕННОМ свежем состоянии (счётчик 1, а не 2 из FAILED-снимка; state_version 2, а не 3) — накопленные данные FAILED-источника в экземпляр не попадают |
| Поведение COMPLETED, RESET и остальных | COMPLETED — отказ (терминальный штатный статус); RESET — отказ (снимок без накопленного исполнения); CREATED — отказ (снимок невозможен); цель restore — только заранее подготовленный INITIALIZED (restore в RESET отклоняется с объяснением; ACTIVE/PAUSED-цель — отказ) |
| Штатное восстановление ACTIVE snapshot в подготовленный экземпляр сохранено | restore ACTIVE/PAUSED/INITIALIZED-снимка в INITIALIZED-цель работает; lifecycle_status экземпляра после restore остаётся INITIALIZED (явный start() владельца); PAUSED-снимок восстанавливается штатно |
| Не допускать неявного изменения lifecycle | restore никогда не меняет `_status` и не создаёт переходов; протестировано |

**Тесты (новые/обновлённые, test_d_state.py)**:
`test_restore_rejects_failed_snapshot_and_does_not_bypass` (сценарий ТЗ
с последующим запуском), `test_restore_rejects_completed_snapshot`,
`test_restore_rejects_reset_snapshot`,
`test_restore_rejects_unknown_lifecycle_status_value`,
`test_restore_accepts_paused_snapshot_then_explicit_start`,
`test_restore_accepts_initialized_snapshot`,
`test_restore_target_must_be_prepared_initialized`,
`test_restore_does_not_change_lifecycle_status_implicitly`,
`test_restore_roundtrip_continues_cursor` (обновлён),
`test_restore_allowed_only_before_activation` (переписан под новую
политику), `test_snapshot_store_save_load_roundtrip` (обновлён:
COMPLETED-снимок из хранилища НЕ восстанавливается) +
`test_snapshot_store_roundtrip_of_restorable_snapshot` (штатный цикл).

## 3. Пункт 2 ТЗ — Strengthened RuntimeState integrity

**Проблема**: проверялись только неизвестные block_id; отсутствие
состояния обязательного stateful-блока, отсутствующие поля payload,
несогласованность счётчика/курсора, дубликаты и некорректные типы
приводили бы к KeyError/TypeError или прошли бы незамеченными.

**Решение** (`strategy_runtime/state.py`):

| Требование ТЗ | Реализация |
|---|---|
| Обязательные состояния stateful-блоков (состав = Definition + зарегистрированные реализации) | `_resolve_executors` фиксирует `stateful_ids`; `integrity_check(instance_ids, stateful_instance_ids)`: missing stateful → отказ; stateless с состоянием → отказ; неизвестный block_id → отказ (прежняя проверка сохранена) |
| Отсутствие состояния обязательного stateful-блока отклоняется | да — сообщение перечисляет отсутствующие instance_id |
| Неизвестные block states отклоняются | да |
| Строгая проверка обязательных полей snapshot | `validate_snapshot_envelope`: все 10 ключей STATE_PAYLOAD_KEYS обязательны; отсутствие любого → `StateIntegrityError` с перечнем (не KeyError) |
| Согласованность events_processed / processed_event_ids / last_event | инвариант: `events_processed == 0 ⇔ last_event is None ⇔ processed ids пуст`; при `> 0`: длина набора == счётчику, event_id последнего события ∈ набору, sequence_number последнего == счётчику (нумерация потока с 1 непрерывна); проверяется и в envelope-валидации, и в integrity_check «живых» состояний |
| Дубликаты processed_event_ids отклоняются ДО frozenset | проверка повторов выполняется на СПИСКЕ в envelope-валидации до `rebuild_state_from_payload` (frozenset) |
| Типы и диапазоны всех полей | state_version/event_stream_epoch (int ≥ границы, bool запрещён), events_processed (int ≥ 0), session_open (строго bool), last_price (null или конечное положительное число), last_bar (та же схема, что событие BAR_CLOSED — переиспользована `events.validate_bar_payload`), last_event (точный набор ключей; event_id/source — строки ≤ 128; event_type — известный тип; event_time — ISO-8601 UTC; sequence_number int ≥ 1), processed_event_ids (список непустых строк ≤ 128), block states — отображения |
| Контролируемый fail-closed, не KeyError/TypeError | все нарушения → `StateIntegrityError` (несовместимая версия формата → `StateVersionMismatch`) |

**Тесты** (test_d_state.py, штамп content_sha256 пересчитывается —
проверяется структурная/семантическая целостность, как разрешено ТЗ):
пять обязательных сценариев ТЗ —
`test_restore_rejects_missing_stateful_block_state` (удалено состояние
конкретного блока `counter`),
`test_restore_rejects_missing_processed_event_id`,
`test_restore_rejects_changed_events_processed`,
`test_restore_rejects_last_event_without_cursor_consistency`
(sequence_number ≠ счётчику; event_id вне набора; курсор при нуле
событий), `test_restore_rejects_missing_each_mandatory_state_field`
(параметризовано по всем 10 обязательным полям); дополнительно —
дубликаты, session_open не-bool, last_price (0, отрицательная, строка,
bool, не-число; NaN/Inf — отказ канонического слоя H.2 на штампе + второй
рубеж в валидаторе состояния), last_bar (протёртая свеча, нарушенная
OHLC-геометрия), event_stream_epoch, поля last_event, stateless-блок со
состоянием, не-отображение block state, `test_state_invariants_hold_on_live_instances`
(инварианты на живых состояниях).

## 4. Пункт 3 ТЗ — Bind RuntimeEvent to execution_run_id

**Проблема**: RuntimeEvent содержал `source`, но не имел отдельной
проверяемой привязки к execution run; событие одного прогона могло быть
обработано экземпляром другого прогона.

**Решение** (`strategy_runtime/events.py`, `instance.py`, `errors.py`):

| Требование ТЗ | Реализация |
|---|---|
| Явная идентичность execution_run_id в контракте события | новое ОБЯЗАТЕЛЬНОЕ поле `execution_run_id` (snake_case, паттерн H.2); отсутствие/некорректное значение → `InvalidEvent` на сборке события |
| Проверка соответствия run identity события identity экземпляра | `process_event`: после проверки инструмента — `event.execution_run_id != identity.execution_run_id` → НОВАЯ ошибка `ExecutionRunMismatch` (семантика прогона не перегружает InstrumentMismatch) |
| Событие одного run не принимается другим run даже при совпадающем instrument_id | проверка выполняется до дедупа/последовательности; порядок: ACTIVE → тип → instrument → execution_run → stream_epoch → duplicate → sequence → time |
| source сохранён как отдельная identity источника данных | да: source — метка фида/источника, не участвует в проверке прогона (документировано) |
| Обновлены документация и тестовые фабрики | RUNTIME_API_SPECIFICATION §4/§6, EVENT_PROCESSING_SPECIFICATION §1/§2.4; `tests_helpers.canonical_event` (execution_run_id, по умолчанию run_a) и все межэкземплярные тесты передают run явно |

**Тест**: обязательный сценарий ТЗ —
`test_f_isolation.py::test_event_of_one_run_not_accepted_by_other_run_instance`
(два SBER-экземпляра Run A / Run B; корректный instrument_id=sber, но
execution_run_id=run_b → экземпляру Run A: `ExecutionRunMismatch`;
state, trace и state_version ПОБИТОВО не изменены; зеркальный случай);
также `test_c_events.py::test_foreign_execution_run_rejected_same_instrument`
(trace не изменён, своё событие принимается), включение в матрицу
fail-closed `test_every_controlled_error_leaves_state_unchanged`,
контрактные тесты execution_run_id в `test_invalid_envelope_fields_rejected`.

## 5. Пункт 4 ТЗ — RESET_REQUESTED semantics

**Проблема**: после сброса курсор обнулялся, но события старого потока
с «правильным» sequence_number были неотличимы от событий нового потока;
поведение при повторной доставке RESET_REQUESTED не было формализовано.

**Решение** (`strategy_runtime/events.py`, `state.py`, `instance.py`):

| Требование ТЗ | Реализация |
|---|---|
| Документировано, как меняется sequence cursor после RESET_REQUESTED | каждый сброс (API `reset()` и RESET_REQUESTED — симметрично) ЗАВЕРШАЕТ текущий поток и начинает новый: `event_stream_epoch + 1`; курсор перезапускается — первое событие нового потока обязано иметь sequence_number == 1 (счётчики events_processed/processed_event_ids/last_event обнулены) |
| Повторная доставка того же RESET_REQUESTED | (а) сразу после сброса — InvalidLifecycleTransition (обработка только в ACTIVE); (б) после initialize()+start() — OutOfOrderEvent по stream_epoch (событие старого потока); «обход» невозможен |
| Исключена неоднозначность старой/новой последовательности | события несут `stream_epoch`; экземпляр принимает события только ТЕКУЩЕГО потока (`event_stream_epoch` состояния); событие старого/опережающего потока отклоняется OutOfOrderEvent независимо от sequence_number |
| event stream epoch/generation без нарушения детерминизма | введён `stream_epoch` (поле события) и `event_stream_epoch` (поле состояния, schema v2); epoch — детерминированная функция последовательности сбросов: replay с одинаковыми операциями даёт побитово одинаковое состояние, включая epoch; никаких системных часов/случайности |
| Тесты duplicate RESET_REQUESTED и продолжение потока после сброса | `test_duplicate_reset_requested_rejected_no_bypass`, `test_reset_requested_event_performs_controlled_reset` (продолжение в новом потоке), `test_stale_and_future_stream_events_rejected`, `test_reset_status_and_reinitialization` (b_lifecycle), `test_replay_after_reset_matches_fresh_run` + `test_replay_with_reset_is_deterministic_including_epoch` (determinism) |

Следствие для формата: schema состояния/snapshot подняты
runtime_state_v1 → v2 и runtime_snapshot_v1 → v2 (новое обязательное
поле `event_stream_epoch`); автоматической миграции нет — snapshot v1
отклоняется `StateVersionMismatch` (прецедент ТЗ §12). Записи журнала
содержат `stream_epoch`/`stream_epoch_after`; EventProcessingResult —
`stream_epoch` (для сброса — НОВЫЙ поток).

## 6. Пункт 5 ТЗ — Scope and immutability (соблюдено)

* H.2, H.2.1, H.2.1.1 и все предыдущие стадии НЕ изменены:
  SHA-256 всех 66 файлов базы совпадают с принятым состоянием (59
  манифестных записей + 6 интеграционных якорей, включая 5 файлов,
  исправленных H.2.1/H.2.1.1 и сверенных с их якорями); манифесты
  поставок H.2.1 (25 записей) и H.2.1.1 (11 записей) — все OK;
  рабочая копия базы побитово равна эталонной — 0 расхождений.
* Принятые SHA-якоря не изменены (проверка в §1–2
  PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt; золотые якоря H.2
  перепроверены тестом test_i_compat.py).
* Торговых стратегий/логики, брокеров, ордеров, сети, LIVE, реальных
  денег, FORCE_TRADE не добавлено — AST-тесты test_h_safety.py зелёные
  (импорты, вызовы, символы, статусы).
* Оптимизация параметров и изменение стратегических контрактов — нет
  (контракты H.2 используются как есть; test_i_compat.py зелёный).

## 7. Пункт 6 ТЗ — Verification and delivery (результаты)

| Набор | Требование ТЗ | Python 3.11.6 | Python 3.12.16 |
|---|---|---|---|
| H.3 (исправленный) | запуск | **146 passed** | **146 passed** |
| H.2 | 159 passed, 1 skipped | 159 passed, 1 skipped | 159 passed, 1 skipped |
| H.2.1 | 58 passed | 58 passed | 58 passed |
| H.2.1.1 | 30 passed | 30 passed | 30 passed |

* Повторная проверка SHA-256 всех файлов предыдущей базы — без
  изменений (см. §6 и PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt).
* Манифест H.3 пересчитан (SHA256_MANIFEST.txt; `sha256sum --check`).
* Сетевые/брокерские/торговые зависимости отсутствуют — AST-тесты
  (test_h_safety.py::test_no_network_broker_or_process_imports,
  test_no_file_io_eval_or_process_calls_in_runtime,
  test_force_trade_absent_from_sources_and_symbols,
  test_no_order_execution_symbols_in_runtime_api) — зелёные.
* Поведенческие тесты изоляции/replay/fail-closed — зелёные
  (ISOLATION_AND_DETERMINISM_TEST_REPORT.md; полные логи —
  TEST_RESULTS_H3_CORRECTIONS.txt).

## 8. Совокупная статистика тестов H.3

Было 100 → стало 146 (+46, включая параметризованные). По файлам
(фактический сбор pytest --collect-only): test_a_identity 9,
test_b_lifecycle 9, test_c_events 20, test_d_state 57 (включая
параметризованные негативные тесты целостности), test_e_registry 15,
test_f_isolation 8, test_g_determinism 7, test_h_safety 9,
test_i_compat 12 = 146. Все тесты проверяют РЕАЛЬНЫЕ эффекты
(состояние/trace/версии побитово), а не наличие классов/методов.

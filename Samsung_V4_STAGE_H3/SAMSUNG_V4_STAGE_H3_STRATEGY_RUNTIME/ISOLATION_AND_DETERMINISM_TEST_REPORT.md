# SAMSUNG V4 — STAGE H.3 (корректировки H.3.1, включая финальную
# корректировку контракта журнала)
# ISOLATION AND DETERMINISM TEST REPORT
# Доказательная отчётность: изоляция состояния и детерминизм

Дата прогона: 2026-11-30. Среда: песочница Linux, Python 3.11.6
(собран из исходников python.org, SHA проверен) и Python 3.12.16
(вторичная проверка). Полные логи — TEST_RESULTS_H3_CORRECTIONS.txt
(точечные корректировки) и TEST_RESULTS_H3_1_FINAL_TRACE.txt
(после финальной корректировки журнала).

## 1. Сводка

| Проверка | Тесты | Результат |
|---|---|---|
| H.3 (после корректировок H.3.1 и финальной корректировки журнала) | 150 | 150 passed, 0 failed |
| — Python 3.11.6 | 150 | 150 passed |
| — Python 3.12.16 | 150 | 150 passed |
| Изоляция состояния (поведенческая) | test_f_isolation.py (8) | все зелёные |
| Детерминизм и replay | test_g_determinism.py (7) | все зелёные |
| Регрессия базы | H.2 / H.2.1 / H.2.1.1 | 159+1 / 58 / 30 — без изменений |

## 2. Изоляция состояния (ТЗ H.3 §4, §15)

Центральное требование: одна Definition + один Profile на четырёх
парах (instrument, run) — ЧЕТЫРЕ независимых экземпляра. Проверяется
ФАКТИЧЕСКОЕ поведение при последовательной обработке событий, а не
«разные Python-объекты»:

| Тест | Что доказывает |
|---|---|
| test_four_instances_are_independent_under_interleaving | чередующиеся события 4 экземпляров: счётчик каждого отражает ТОЛЬКО его события (5/2/1/4); last_price, сессии и блоковые состояния независимы; delta-блок каждого экземпляра считает только свои цены |
| test_state_of_others_unchanged_by_foreign_events | 5 событий на sber/run_a: его SHA-256 состояния изменился, SHA-256 трёх остальных побитово НЕ изменились (нет утечки) |
| test_reset_of_one_instance_does_not_touch_others | manager.reset_instance("rti_0001"): сброшенный — свежее состояние, у остальных SHA-256 побитово прежние; восстановленный в работу экземпляр продолжает с sequence_number=1, чужие курсоры не тронуты |
| test_completion_and_termination_are_isolated | complete()+terminate() sber/run_b: остальные 3 продолжают обработку без изменений состояния |
| test_manager_find_returns_exact_pairs | поиск по (execution_run_id, instrument_id) возвращает ровно нужные экземпляры |
| test_terminate_active_instance_refused | удаление ACTIVE запрещено (InvalidLifecycleTransition) |
| test_isolation_survives_snapshot_restore_between_instances | snapshot sber/run_a НЕ восстанавливается в gazp/run_a: StateIntegrityError по identity; чужое состояние не проникает |
| test_event_of_one_run_not_accepted_by_other_run_instance | [H.3.1] два экземпляра SBER (Run A, Run B): событие с корректным instrument_id=sber, но execution_run_id=run_b передаётся экземпляру Run A — ExecutionRunMismatch; state, trace и state_version ПОБИТОВО не изменены; зеркальный случай тоже |

Проверка identity-изоляции в restore: конверт tamper'ится по
instrument_id с ПЕРЕСЧИТАННЫМ штампом — отклонение происходит именно
на несовпадении identity (test_d_state.py::
test_restore_rejects_foreign_identity).

## 3. Детерминизм и replay (ТЗ H.3 §9, §15)

| Тест | Что доказывает |
|---|---|
| test_replay_twice_identical_state_trace_outputs | одинаковая последовательность на двух экземплярах (детерминированные генераторы): побитово одинаковые результаты каждого события, state_sha256, execution trace и ПОЛНЫЕ snapshot-конверты |
| test_generated_instance_id_does_not_affect_computation | uuid-генератор vs SequentialIdGenerator: идентификаторы разные, а результаты/состояние/trace побитово совпадают; runtime_instance_id отсутствует в state payload (ТЗ §9) |
| test_replay_after_reset_matches_fresh_run | повтор прогона после reset воспроизводит контент состояния и СЕГМЕНТ ТЕКУЩЕГО ПОТОКА журнала свежего прогона; версии монотонны (6 → 7 reset → 8 init → 13); события после reset доставляются в НОВОМ потоке (epoch 2) [H.3.1]; append-only журнал replayed содержит историю epoch 1 (5 записей) + запись сброса + epoch 2 (5 записей) [финальная корректировка H.3.1] |
| test_replay_with_reset_is_deterministic_including_epoch | [H.3.1] одинаковая последовательность операций (включая reset) даёт ПОБИТОВО одинаковое состояние, ВКЛЮЧАЯ event_stream_epoch, и ПОБИТОВО одинаковый ПОЛНЫЙ append-only журнал (история epoch 1 + запись сброса + события epoch 2, 11 записей) — replay детерминирован вместе с записями сброса [финальная корректировка H.3.1] |
| test_interleaved_instances_match_solo_runs | результаты экземпляра при чередовании с другим — идентичны его одиночному прогону (межэкземплярное влияние отсутствует) |
| test_no_hidden_nondeterminism_sources_in_trace | журнал не содержит системного времени/случайности; метки — только из событий |
| test_same_sequence_on_second_instrument_same_results | тот же план событий на другом инструменте — идентичные результаты вычисления |

Дополнительный детерминизм состояния: state_sha256 — канонический
SHA-256 payload состояния; два экземпляра с одинаковыми входами дают
одинаковый отпечаток независимо от генератора идентификаторов.

## 4. Состояние и восстановление (ТЗ H.3 §7, §12)

| Тест | Что доказывает |
|---|---|
| test_snapshot_readonly_and_isolated | snapshot заморожен (запись отклоняется на любом уровне); ранее снятый snapshot не меняется при новых событиях |
| test_snapshot_envelope_structure | структура конверта runtime_snapshot_v2 [H.3.1]; state payload содержит event_stream_epoch и НЕ содержит runtime_instance_id |
| test_state_payload_is_readonly | прямой доступ к payload заморожен |
| test_restore_roundtrip_continues_cursor | восстановление ACTIVE snapshot в подготовленный INITIALIZED ([H.3.1]); lifecycle не изменяется; state_sha256 совпадает, курсор продолжает с 3, дедуп работает после restore |
| test_restore_does_not_change_lifecycle_status_implicitly | [H.3.1] restore не активирует экземпляр: обработка в INITIALIZED по-прежнему запрещена до явного start() |
| test_restore_rejects_foreign_identity / corrupted_stamp / unknown_state_schema / unknown_snapshot_schema / broken_structure | все классы повреждений отклоняются (StateIntegrityError / StateVersionMismatch) |
| test_restore_rejects_failed_snapshot_and_does_not_bypass | [H.3.1] FAILED snapshot отклоняется (InvalidLifecycleTransition); последующий запуск продолжает исполнение на СОБСТВЕННОМ свежем состоянии — обход FAILED невозможен |
| test_restore_rejects_completed_snapshot / reset_snapshot / unknown_lifecycle_status_value | [H.3.1] терминальные и бессмысленные статусы-источники отклоняются; неизвестный статус — StateIntegrityError |
| test_restore_accepts_paused_snapshot_then_explicit_start / accepts_initialized_snapshot | [H.3.1] штатные статусы-источники восстанавливаются; активация — явным start() |
| test_restore_target_must_be_prepared_initialized | [H.3.1] цель restore — только INITIALIZED (ACTIVE/RESET/… отклоняются) |
| test_restore_rejects_missing_stateful_block_state / state_of_stateless_block | [H.3.1] состав blocks строго = stateful-набор Definition+реализаций |
| test_restore_rejects_missing_processed_event_id / changed_events_processed / last_event_without_cursor_consistency / duplicate_processed_event_ids | [H.3.1] согласованность events_processed/processed_event_ids/last_event; дубликаты до frozenset |
| test_restore_rejects_missing_each_mandatory_state_field (10 параметров) | [H.3.1] отсутствие любого обязательного поля — контролируемый StateIntegrityError (не KeyError) |
| test_restore_rejects_non_bool_session_open / invalid_last_price / non_finite_last_price / invalid_last_bar / invalid_event_stream_epoch / invalid_last_event_fields / non_mapping_block_state | [H.3.1] типы и диапазоны всех полей состояния |
| test_state_invariants_hold_on_live_instances | [H.3.1] инварианты выполняются на «живых» состояниях (не только restore) |
| test_snapshot_store_* | write-once, отказ повреждённого файла, отказ несуществующего каталога, отказ чужой версии формата; COMPLETED snapshot не восстанавливается |

## 5. Журнал тестового прогона (Python 3.11.6)

```
$ cd Samsung_V4_STAGE_H3/SAMSUNG_V4_STAGE_H3_STRATEGY_RUNTIME
$ python3.11 -m pytest tests/ -q
........................................................................ [ 96%]
......                                                                   [100%]
150 passed in 1.69s
```

Регрессия принятой базы (после H.3.1, те же файлы базы):

```
H.2    (Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED): 159 passed, 1 skipped
H.2.1  (.../SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS): 58 passed
H.2.1.1(.../SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS): 30 passed
SHA-256 всех файлов базы до/после: 0 расхождений
```

## 6. Контроль «тесты выполняются против интегрированной базы»

conftest.py H.3 содержит fail-closed гейт: (1) validators/immutability.py
присутствует; (2) импортированный strategy_definitions/model.py
физически лежит в найденной папке интегрированной базы; (3) его
SHA-256 равен принятому якорю H.2.1.1
(41da2575…0871090). «Тихого» прогона против посторонней копии
контрактов быть не может.

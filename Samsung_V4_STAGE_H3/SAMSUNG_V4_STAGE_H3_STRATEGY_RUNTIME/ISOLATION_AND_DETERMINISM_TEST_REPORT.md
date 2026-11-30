# SAMSUNG V4 — STAGE H.3 — ISOLATION AND DETERMINISM TEST REPORT
# Доказательная отчётность: изоляция состояния и детерминизм

Дата прогона: 2026-11-30. Среда: песочница Linux, Python 3.11.6
(собран из исходников python.org, SHA проверен) и Python 3.12.16
(вторичная проверка). Полные логи — TEST_RUN_INSTRUCTIONS.md §5.

## 1. Сводка

| Проверка | Тесты | Результат |
|---|---|---|
| H.3 (новые тесты) | 100 | 100 passed, 0 failed |
| — Python 3.11.6 | 100 | 100 passed |
| — Python 3.12.16 | 100 | 100 passed |
| Изоляция состояния (поведенческая) | test_f_isolation.py (7) | все зелёные |
| Детерминизм и replay | test_g_determinism.py (6) | все зелёные |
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

Проверка identity-изоляции в restore: конверт tamper'ится по
instrument_id с ПЕРЕСЧИТАННЫМ штампом — отклонение происходит именно
на несовпадении identity (test_d_state.py::
test_restore_rejects_foreign_identity).

## 3. Детерминизм и replay (ТЗ H.3 §9, §15)

| Тест | Что доказывает |
|---|---|
| test_replay_twice_identical_state_trace_outputs | одинаковая последовательность на двух экземплярах (детерминированные генераторы): побитово одинаковые результаты каждого события, state_sha256, execution trace и ПОЛНЫЕ snapshot-конверты |
| test_generated_instance_id_does_not_affect_computation | uuid-генератор vs SequentialIdGenerator: идентификаторы разные, а результаты/состояние/trace побитово совпадают; runtime_instance_id отсутствует в state payload (ТЗ §9) |
| test_replay_after_reset_matches_fresh_run | повтор прогона после reset воспроизводит контент состояния и журнала свежего прогона; версии монотонны (6 → 7 reset → 8 init → 13) |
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
| test_snapshot_envelope_structure | структура конверта runtime_snapshot_v1; state payload НЕ содержит runtime_instance_id |
| test_state_payload_is_readonly | прямой доступ к payload заморожен |
| test_restore_roundtrip_continues_cursor | восстановление в экземпляр с той же identity: state_sha256 совпадает, курсор продолжает с 3, дедуп работает после restore |
| test_restore_rejects_foreign_identity / corrupted_stamp / unknown_state_schema / unknown_snapshot_schema / broken_structure | все классы повреждений отклоняются (StateIntegrityError / StateVersionMismatch) |
| test_restore_allowed_only_before_activation | restore только из INITIALIZED/RESET |
| test_snapshot_store_* | write-once, отказ повреждённого файла, отказ несуществующего каталога, отказ чужой версии формата |

## 5. Журнал тестового прогона (Python 3.11.6)

```
$ cd Samsung_V4_STAGE_H3/SAMSUNG_V4_STAGE_H3_STRATEGY_RUNTIME
$ python3.11 -m pytest tests/ -q
........................................................................ [ 72%]
............................                                             [100%]
100 passed in 1.02s
```

Регрессия принятой базы (после H.3, те же файлы базы):

```
H.2    (Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED): 159 passed, 1 skipped
H.2.1  (.../SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS): 58 passed
H.2.1.1(.../SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS): 30 passed
SHA-256 всех 66 файлов базы до/после: 0 расхождений
```

## 6. Контроль «тесты выполняются против интегрированной базы»

conftest.py H.3 содержит fail-closed гейт: (1) validators/immutability.py
присутствует; (2) импортированный strategy_definitions/model.py
физически лежит в найденной папке интегрированной базы; (3) его
SHA-256 равен принятому якорю H.2.1.1
(41da2575…0871090). «Тихого» прогона против посторонней копии
контрактов быть не может.

# SAMSUNG V4 — STAGE H.3 (точечные корректировки H.3.1)
# STATE AND LIFECYCLE SPECIFICATION
# Состояние и жизненный цикл Runtime Instance (фактический код)

> H.3.1 — точечные корректировки перед приёмкой (ТЗ «H.3 — TARGETED
> CORRECTIONS BEFORE ACCEPTANCE»). Изменения против исходного H.3
> commit `bd6cd3b` помечены «[H.3.1]». Модель жизненного цикла (7
> статусов, 15 переходов) НЕ изменялась.

## 1. Модель жизненного цикла

Семь статусов (ТЗ H.3 §5): CREATED, INITIALIZED, ACTIVE, PAUSED,
COMPLETED, FAILED, RESET. Все переходы — явная таблица
`LIFECYCLE_TRANSITIONS` (strategy_runtime/lifecycle.py); любой
переход вне таблицы — `InvalidLifecycleTransition` с диагностикой
(текущий статус, операция, перечень допустимых операций).

### 1.1 Полная таблица переходов

| # | Из | Операция | В | Действия / состояние |
|---|----|----------|---|----------------------|
| 1 | CREATED | initialize | INITIALIZED | resolve исполнителей всех блоков (fail-closed); создание свежего состояния state_version=1, event_stream_epoch=1 [H.3.1]; журнал пуст по построению (append-only: очистки нет, финальная корректировка H.3.1) |
| 2 | RESET | initialize | INITIALIZED | то же, но state_version = prev + 1 (монотонно); event_stream_epoch СОХРАНЯЕТСЯ (он уже увеличен выполненным сбросом) [H.3.1]; журнал СОХРАНЯЕТСЯ (append-only: история прежнего потока + запись сброса; финальная корректировка H.3.1) |
| 3 | INITIALIZED | start | ACTIVE | состояние не меняется; разрешает process_event |
| 4 | ACTIVE | pause | PAUSED | состояние не меняется; process_event отклоняется |
| 5 | PAUSED | resume | ACTIVE | состояние не меняется |
| 6 | ACTIVE | complete | COMPLETED | состояние не меняется; обработка запрещена навсегда (до reset) |
| 7 | PAUSED | complete | COMPLETED | то же |
| 8 | INITIALIZED | fail | FAILED | состояние СОХРАНЯЕТСЯ для диагностики; fail_reason фиксируется |
| 9 | ACTIVE | fail | FAILED | то же |
| 10 | PAUSED | fail | FAILED | то же |
| 11 | INITIALIZED | reset | RESET | состояние пересоздаётся; state_version + 1; **event_stream_epoch + 1** [H.3.1]; запись сброса ДОБАВЛЯЕТСЯ В КОНЕЦ append-only журнала (история событий сохраняется; финальная корректировка H.3.1) |
| 12 | ACTIVE | reset | RESET | то же |
| 13 | PAUSED | reset | RESET | то же |
| 14 | COMPLETED | reset | RESET | то же |
| 15 | FAILED | reset | RESET | то же |

Все остальные пары (статус, операция) запрещены: 7 × 7 − 15 = 34
запрещённые комбинации, каждая покрывается тестом
(test_b_lifecycle.py::test_all_forbidden_transitions_rejected).

### 1.2 Обоснование модели

ТЗ §5 перечисляет RESET среди состояний. В модели RESET —
самостоятельный статус «сброшен, ожидает повторной инициализации»,
фиксирующий в жизненном цикле ФАКТ сброса (в том числе сброс
COMPLETED/FAILED-экземпляра). Это даёт: (а) единственный выход из
RESET — initialize(); (б) инвариант «состояние согласовано со
статусом» остаётся проверяемым; (в) state_version продолжает
монотонно (+1) — история версий не переписывается.

### 1.3 Повторные операции

Повтор initialize/start/pause/complete/resume — InvalidLifecycleTransition
(таблица не содержит само-переходов); статус и состояние при
отклонённой операции не меняются (test_b_lifecycle.py::
test_repeated_operations_rejected_state_unchanged).

### 1.4 Fail-closed при критической ошибке

Нарушение целостности состояния при фиксации обновления ->
`StateIntegrityError` + НЕМЕДЛЕННЫЙ переход экземпляра в FAILED
(состояние сохранено для диагностики). Продолжение исполнения
невозможно; восстановление — только явный reset() владельца
(test_h_safety.py::test_integrity_violation_transitions_to_failed).

### 1.5 [H.3.1] Политика восстановления snapshot по lifecycle_status

Восстановление состояния из snapshot-конверта (restore_snapshot):

| Статус источника snapshot | Восстановление | Обоснование |
|---|---|---|
| INITIALIZED | РАЗРЕШЕНО | снимок свежего/неактивированного состояния |
| ACTIVE | РАЗРЕШЕНО | штатное восстановление середины исполнения (с курсорами потока) |
| PAUSED | РАЗРЕШЕНО | приостановленное исполнение; активация — явным start() (INITIALIZED -> ACTIVE эквивалентен resume) |
| FAILED | ЗАПРЕЩЕНО (InvalidLifecycleTransition) | терминальный аварийный статус: восстановление его состояния в другой экземпляр позволило бы продолжить исполнение В ОБХОД FAILED; состояние FAILED-экземпляра существует только для диагностики на самом FAILED-экземпляре (до явного reset()) |
| COMPLETED | ЗАПРЕЩЕНО (InvalidLifecycleTransition) | терминальный штатный статус: продолжение исполнения — обход завершения |
| RESET | ЗАПРЕЩЕНО (InvalidLifecycleTransition) | снимок сброшенного состояния не содержит накопленного исполнения — восстанавливать нечего (сброс воспроизводится явно: reset() + initialize()) |
| CREATED | ЗАПРЕЩЕНО (InvalidLifecycleTransition) | снимок невозможен (состояние ещё не создано); для полноты |
| неизвестное значение | ЗАПРЕЩЕНО (StateIntegrityError) | fail-closed на уровне структуры конверта |

Дополнительные правила:
* ЦЕЛЬ восстановления — ЗАРАНЕЕ ПОДГОТОВЛЕННЫЙ экземпляр: только
  статус INITIALIZED (CREATED -> initialize()). Restore в RESET
  отклоняется: единственный выход из RESET — initialize(), который
  пересоздал бы состояние и отбросил восстановленное
  (test_d_state.py::test_restore_target_must_be_prepared_initialized).
* restore НИКОГДА не изменяет lifecycle_status экземпляра (никаких
  неявных переходов): после restore обработка событий по-прежнему
  запрещена до явного start()
  (test_d_state.py::
  test_restore_does_not_change_lifecycle_status_implicitly).
* Негативный сценарий ТЗ корректировок п. 1 покрыт тестом
  test_d_state.py::
  test_restore_rejects_failed_snapshot_and_does_not_bypass: FAILED
  snapshot (накопленное состояние) отклоняется; последующий запуск
  экземпляра продолжает исполнение на СОБСТВЕННОМ свежем состоянии —
  данные FAILED-источника в него не попадают.

Политика зафиксирована константами lifecycle.py:
`RESTORE_TARGET_STATUS`, `SNAPSHOT_STATUSES_RESTORE_ALLOWED`,
`SNAPSHOT_STATUSES_RESTORE_FORBIDDEN` (с обоснованиями).

## 2. Схема состояния runtime_state_v2 [H.3.1]

Состояние — frozen dataclass `RuntimeState`
(strategy_runtime/state.py); любое обновление возвращает НОВЫЙ
объект. Canonical payload (ключи строго закрыты):

| Поле | Тип | Смысл |
|---|---|---|
| schema_version | "runtime_state_v2" | версия формата (поднята с v1: добавлено event_stream_epoch, усилены инварианты) |
| state_version | int ≥ 1 | монотонная версия состояния |
| event_stream_epoch | int ≥ 1 | [H.3.1] номер текущего потока событий; +1 при КАЖДОМ сбросе (API reset() или RESET_REQUESTED) |
| events_processed | int ≥ 0 | число обработанных событий ТЕКУЩЕГО потока |
| last_event | {event_id, event_type, event_time, sequence_number, source} \| null | курсор последнего события |
| session_open | bool | флаг открытой сессии (SESSION_STARTED/ENDED) |
| last_price | float > 0 \| null | последняя нормализованная цена (MARKET_DATA_UPDATE) |
| last_bar | {open, high, low, close, volume} \| null | последняя закрытая свеча (BAR_CLOSED) |
| blocks | {instance_id: frozen mapping} | состояния stateful-блоков (ровно stateful-набор) |
| processed_event_ids | sorted list[str] | контроль повторной доставки ТЕКУЩЕГО потока |

Инварианты (integrity_check(instance_ids, stateful_instance_ids),
fail-closed — [H.3.1] расширен и ужесточён):
* state_version/events_processed/event_stream_epoch — целые в границах
  (bool не является int);
* session_open — строго bool; last_price — null или конечное
  положительное число; last_bar — null или валидная свеча (та же
  схема, что событие BAR_CLOSED: validate_bar_payload events.py);
* **согласованность курсора**: events_processed == 0 ⇔ last_event is
  None ⇔ processed_event_ids пуст; при events_processed > 0 длина
  набора равна счётчику, last_event присутствует, его event_id входит
  в набор, а sequence_number равен events_processed (нумерация потока
  начинается с 1 и непрерывна);
* **состав blocks совпадает с набором stateful-блоков Definition и
  зарегистрированных реализаций**: отсутствующее состояние любого
  обязательного stateful-блока отклоняется; неизвестные block states
  отклоняются; состояние у stateless-блока отклоняется; каждое
  block state — отображение;
* весь payload — безопасный JSON (без NaN/Infinity/циклов);
* любое нарушение — контролируемое `StateIntegrityError`, никогда —
  KeyError/TypeError.

### 2.1 Версионирование

state_version: 1 после initialize из CREATED; +1 на КАЖДОЕ
зафиксированное обновление (обработанное событие) и на reset/init из
RESET. event_stream_epoch [H.3.1]: 1 после initialize из CREATED; +1
на каждый сброс (reset() или RESET_REQUESTED); initialize() из RESET
сохраняет поток (он уже увеличен сбросом). Восстановление из snapshot
принимает версии snapshot (восстановление — явная операция,
документировано). Монотонность исключает «переписывание» состояния
задним числом.

**Смена формата [H.3.1]**: runtime_state_v1 → runtime_state_v2 и
runtime_snapshot_v1 → runtime_snapshot_v2 (добавлено обязательное поле
event_stream_epoch; усилены инварианты). Автоматической миграции НЕ
существует: snapshot формата v1 отклоняется (StateVersionMismatch),
прецедент ТЗ H.3 §12.

### 2.2 Изоляция состояния

Состояние существует ТОЛЬКО внутри RuntimeInstance; RuntimeManager
не содержит общего изменяемого состояния стратегий. Экземпляры
различаются identity (instrument_id, execution_run_id, …) и физически
не разделяют состояние: блоковые состояния и курсор событий живут в
frozen-структуре каждого экземпляра. Изоляция доказана ПОВЕДЕНЧЕСКИ
(чередующиеся события, reset, завершение — test_f_isolation.py).

### 2.3 Защита от внешней мутации

* наружу не отдаётся ни одной ссылки на внутреннее состояние;
* `state_payload()` и `snapshot()` возвращают рекурсивно замороженные
  структуры (validators.immutability.deep_freeze) — любая попытка
  записи отклоняется TypeError/AttributeError;
* события хранят payload в замороженном виде; блоковые состояния
  пересоздаются через deep_freeze.

## 3. Snapshot и восстановление

### 3.1 Конверт runtime_snapshot_v2 [H.3.1]

```
{
  "snapshot_schema_version": "runtime_snapshot_v2",
  "stage": "H.3",
  "identity": {…8 полей RuntimeInstanceIdentity…},
  "lifecycle_status": "ACTIVE|…",           // строго валидируется (§1.5)
  "state": {…runtime_state_v2…},
  "content_sha256": "<canonical sha256 над payload БЕЗ штампа>"
}
```

Штамп — принятый механизм validators.persistence H.2
(stamp_document/verify_document_stamp). snapshot() возвращает
deep-freeze конверт — read-only по построению. lifecycle_status
СОХРАНЯЕТСЯ в конверте и теперь СТРОГО ВАЛИДИРУЕТСЯ при
восстановлении (§1.5).

### 3.2 Правила restore_snapshot (fail-closed, [H.3.1])

Допустимые статусы-цели: только INITIALIZED (заранее подготовленный
экземпляр). Допустимые статусы-источники: INITIALIZED, ACTIVE, PAUSED
(§1.5; FAILED/COMPLETED/RESET/CREATED и неизвестные значения —
контролируемый отказ).

Последовательность проверок:
1. статус экземпляра-цели == INITIALIZED → иначе
   InvalidLifecycleTransition (для RESET — с объяснением);
2. snapshot_schema_version == runtime_snapshot_v2 → иначе
   StateIntegrityError;
3. content_sha256 сходится с содержимым → иначе StateIntegrityError
   (повреждение/правка задним числом);
4. lifecycle_status конверта — известный статус модели → иначе
   StateIntegrityError; статус ∈ {INITIALIZED, ACTIVE, PAUSED} →
   иначе InvalidLifecycleTransition (с обоснованием из
   SNAPSHOT_STATUSES_RESTORE_FORBIDDEN);
5. identity конверта ПОБИТОВО равна identity экземпляра (все 8 полей)
   → иначе StateIntegrityError (восстановление чужого состояния
   запрещено);
6. state.schema_version == runtime_state_v2 → иначе
   StateVersionMismatch (автоматической миграции нет);
7. структура состояния: все обязательные поля присутствуют; типы и
   диапазоны корректны; согласованность events_processed /
   processed_event_ids / last_event; дубликаты event_id отклоняются
   ДО преобразования в frozenset; состав blocks равен набору
   stateful-блоков Definition с зарегистрированными реализациями →
   любое нарушение — StateIntegrityError (никогда KeyError/TypeError).

Восстановление = повторное создание экземпляра с ТОЙ ЖЕ явной
runtime_instance_id (после terminate прежнего). Курсор событий
(последняя последовательность, обработанные event_id, номер потока)
восстанавливается — дедупликация работает и после restore; события
должны принадлежать восстановленному потоку (event_stream_epoch).

Ограничение (документировано честно): execution trace в snapshot НЕ
входит (состояние входит). Журнал — append-only журнал КОНКРЕТНОГО
объекта RuntimeInstance и восстанавливается replay-механикой
(детерминизм делает повторный прогон тривиальным — прецедент H.1.1
§5). restore журнал НЕ очищает (append-only, финальная корректировка
H.3.1): в штатном потоке подготовки он пуст по построению (restore
направлен в заранее подготовленный INITIALIZED-экземпляр); записи,
существовавшие у объекта до restore (например, после цикла сброса),
сохраняются — журнал продолжает отражать всё исполнение объекта.

## 4. Reset и поток событий [H.3.1]

Две формы:
* API: `reset()` (или `manager.reset_instance(id)`) — из
  INITIALIZED/ACTIVE/PAUSED/COMPLETED/FAILED;
* событие: RESET_REQUESTED (payload {}), обрабатывается в ACTIVE,
  принадлежит ТЕКУЩЕМУ потоку (stream_epoch проверяется как у любого
  события).

Эффект (одинаковый): fresh-состояние (events_processed=0, курсоры
null, session_open=False, блоковые состояния = initial), state_version
+1; запись о сбросе ДОБАВЛЯЕТСЯ В КОНЕЦ append-only журнала —
история ранее успешно обработанных событий сохраняется, запись сброса
становится последней (финальная корректировка H.3.1; trigger:
"api"|"event"; запись содержит stream_epoch_after).

СЕМАНТИКА ПОТОКА СОБЫТИЙ (формальное определение, ТЗ корректировок п. 4):
* каждый сброс ЗАВЕРШАЕТ текущий поток событий и начинает НОВЫЙ:
  event_stream_epoch = предыдущий + 1;
* курсор последовательности перезапускается: первое событие нового
  потока обязано иметь sequence_number == 1 (счётчики events_processed/
  processed_event_ids/last_event обнулены вместе с накопленным
  состоянием);
* событие (в том числе повторная доставка того же RESET_REQUESTED)
  устаревшего потока отклоняется по stream_epoch (OutOfOrderEvent)
  НЕЗАВИСИМО от своего sequence_number — неоднозначность «старой» и
  «новой» последовательности исключена; опережающий поток (epoch
  больше текущего) отклоняется так же;
* повторная доставка того же RESET_REQUESTED: (а) сразу после сброса —
  отказ жизненного цикла (обработка только в ACTIVE); (б) после
  initialize()+start() — отказ по stream_epoch (событие из старого
  потока); «обход» через повторную доставку невозможен
  (test_c_events.py::test_duplicate_reset_requested_rejected_no_bypass);
* продолжение потока после сброса: initialize() + start(), затем
  события НОВОГО потока с sequence_number с 1
  (test_c_events.py::test_reset_requested_event_performs_controlled_reset,
  test_b_lifecycle.py::test_reset_status_and_reinitialization);
* epoch — детерминированная функция последовательности сбросов:
  replay с одинаковыми операциями даёт побитово одинаковое состояние,
  включая event_stream_epoch (test_g_determinism.py::
  test_replay_with_reset_is_deterministic_including_epoch).

## 5. Транзакционность обновления

Порядок обработки события (process_event):
1. статус ACTIVE (иначе InvalidLifecycleTransition);
2. тип RuntimeEvent (InvalidEvent);
3. instrument_id (InstrumentMismatch);
4. [H.3.1] execution_run_id == execution run экземпляра
   (ExecutionRunMismatch; событие одного прогона не принимается
   экземпляром другого прогона даже при совпадающем instrument_id);
5. [H.3.1] stream_epoch == event_stream_epoch состояния
   (OutOfOrderEvent; событие устаревшего/опережающего потока);
6. дедуп event_id (DuplicateEvent);
7. непрерывность sequence_number ВНУТРИ потока (OutOfOrderEvent);
8. монотонность event_time (OutOfOrderEvent);
9. payload-схема типа (проверена ещё при сборке события);
10. исполнение ВСЕХ блоков (без коммита); любая ошибка —
    BlockExecutionError;
11. сборка НОВОГО RuntimeState (replace) → integrity_check →
    замена ссылки + запись журнала + state_version + 1.

Шаги 1–10 не изменяют состояние; коммит атомарен (шаг 11). Проверено
матричным тестом: после каждой контролируемой ошибки состояние
побитово равно исходному (test_h_safety.py::
test_every_controlled_error_leaves_state_unchanged; матрица включает
ExecutionRunMismatch).

Записи журнала (execution trace) [H.3.1] содержат stream_epoch
(для событий) / stream_epoch_after (для сбросов) — поток, в котором
обработано событие / начатый сбросом. EventProcessingResult несёт
stream_epoch (для RESET_REQUESTED — НОВЫЙ поток).

Финальная корректировка H.3.1 — контракт журнала (execution trace):
* журнал APPEND-ONLY в течение всего срока жизни объекта: записи
  только добавляются В КОНЕЦ; никакая операция (reset, initialize,
  restore) не удаляет и не переписывает записи;
* каждая запись заморожена (deep_freeze): попытка изменить кортеж
  или любую запись (включая вложенные block_outputs) отклоняется
  TypeError/AttributeError; повторное получение execution_trace()
  и ранее выданные представления не позволяют изменить внутренний
  журнал;
* сброс (API reset() или RESET_REQUESTED) добавляет запись
  {"kind": "reset", ...} В КОНЕЦ журнала — история ранее успешно
  обработанных событий сохраняется; после initialize() из RESET
  журнал продолжает накапливаться (записи нового потока следуют за
  историей прежнего потока и записью сброса; принадлежность потока
  однозначна по stream_epoch / stream_epoch_after записи);
* детерминизм: одинаковая последовательность операций даёт побитово
  одинаковые журналы у разных экземпляров (test_g_determinism.py::
  test_replay_with_reset_is_deterministic_including_epoch).

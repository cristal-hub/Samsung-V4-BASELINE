# SAMSUNG V4 — STAGE H.3 — STATE AND LIFECYCLE SPECIFICATION
# Состояние и жизненный цикл Runtime Instance (фактический код)

## 1. Модель жизненного цикла

Семь статусов (ТЗ H.3 §5): CREATED, INITIALIZED, ACTIVE, PAUSED,
COMPLETED, FAILED, RESET. Все переходы — явная таблица
`LIFECYCLE_TRANSITIONS` (strategy_runtime/lifecycle.py); любой
переход вне таблицы — `InvalidLifecycleTransition` с диагностикой
(текущий статус, операция, перечень допустимых операций).

### 1.1 Полная таблица переходов

| # | Из | Операция | В | Действия / состояние |
|---|----|----------|---|----------------------|
| 1 | CREATED | initialize | INITIALIZED | resolve исполнителей всех блоков (fail-closed); создание свежего состояния state_version=1; trace := [] |
| 2 | RESET | initialize | INITIALIZED | то же, но state_version = prev + 1 (монотонно); trace := [] |
| 3 | INITIALIZED | start | ACTIVE | состояние не меняется; разрешает process_event |
| 4 | ACTIVE | pause | PAUSED | состояние не меняется; process_event отклоняется |
| 5 | PAUSED | resume | ACTIVE | состояние не меняется |
| 6 | ACTIVE | complete | COMPLETED | состояние не меняется; обработка запрещена навсегда (до reset) |
| 7 | PAUSED | complete | COMPLETED | то же |
| 8 | INITIALIZED | fail | FAILED | состояние СОХРАНЯЕТСЯ для диагностики; fail_reason фиксируется |
| 9 | ACTIVE | fail | FAILED | то же |
| 10 | PAUSED | fail | FAILED | то же |
| 11 | INITIALIZED | reset | RESET | состояние пересоздаётся; state_version + 1; trace := [запись reset] |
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

## 2. Схема состояния runtime_state_v1

Состояние — frozen dataclass `RuntimeState`
(strategy_runtime/state.py); любое обновление возвращает НОВЫЙ
объект. Canonical payload (ключи строго закрыты):

| Поле | Тип | Смысл |
|---|---|---|
| schema_version | "runtime_state_v1" | версия формата |
| state_version | int ≥ 1 | монотонная версия состояния |
| events_processed | int ≥ 0 | число обработанных событий |
| last_event | {event_id, event_type, event_time, sequence_number, source} \| null | курсор последнего события |
| session_open | bool | флаг открытой сессии (SESSION_STARTED/ENDED) |
| last_price | float \| null | последняя нормализованная цена (MARKET_DATA_UPDATE) |
| last_bar | {open, high, low, close, volume} \| null | последняя закрытая свеча (BAR_CLOSED) |
| blocks | {instance_id: frozen mapping} | состояния stateful-блоков |
| processed_event_ids | sorted list[str] | контроль повторной доставки |

Инварианты (integrity_check, fail-closed):
* state_version/events_processed — целые в границах;
* ключи blocks ⊆ instance_id definition;
* весь payload — безопасный JSON (без NaN/Infinity/циклов).

### 2.1 Версионирование

state_version: 1 после initialize из CREATED; +1 на КАЖДОЕ
зафиксированное обновление (обработанное событие) и на reset/init из
RESET. Восстановление из snapshot принимает версию snapshot
(восстановление — явная операция, документировано). Монотонность
исключает «переписывание» состояния задним числом.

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

### 3.1 Конверт runtime_snapshot_v1

```
{
  "snapshot_schema_version": "runtime_snapshot_v1",
  "stage": "H.3",
  "identity": {…8 полей RuntimeInstanceIdentity…},
  "lifecycle_status": "ACTIVE|…",
  "state": {…runtime_state_v1…},
  "content_sha256": "<canonical sha256 над payload БЕЗ штампа>"
}
```

Штамп — принятый механизм validators.persistence H.2
(stamp_document/verify_document_stamp). snapshot() возвращает
deep-freeze конверт — read-only по построению.

### 3.2 Правила restore_snapshot (fail-closed)

Допустимые статусы-источники: INITIALIZED, RESET (до активации или
после сброса; из ACTIVE/PAUSED/COMPLETED/FAILED — InvalidLifecycleTransition).

Последовательность проверок:
1. snapshot_schema_version == runtime_snapshot_v1 → иначе
   StateIntegrityError;
2. content_sha256 сходится с содержимым → иначе StateIntegrityError
   (повреждение/правка задним числом);
3. identity конверта ПОБИТОВО равна identity экземпляра (все 8 полей)
   → иначе StateIntegrityError (восстановление чужого состояния
   запрещено);
4. state.schema_version == runtime_state_v1 → иначе
   StateVersionMismatch (автоматической миграции нет);
5. структура состояния (ключи, типы, инварианты, blocks ⊆ definition)
   → иначе StateIntegrityError.

Восстановление = повторное создание экземпляра с ТОЙ ЖЕ явной
runtime_instance_id (после terminate прежнего). Курсор событий
(последняя последовательность, обработанные event_id) восстанавливается
— дедупликация работает и после restore.

Ограничение (документировано честно): execution trace в snapshot НЕ
входит (состояние входит). После restore журнал пуст до новых
событий; воспроизведение журнала обеспечивается replay-механикой
(детерминизм делает повторный прогон тривиальным — прецедент H.1.1 §5).

## 4. Reset

Две формы:
* API: `reset()` (или `manager.reset_instance(id)`) — из
  INITIALIZED/ACTIVE/PAUSED/COMPLETED/FAILED;
* событие: RESET_REQUESTED (payload {}), обрабатывается в ACTIVE.

Эффект (одинаковый): fresh-состояние (events_processed=0, курсоры
null, session_open=False, блоковые состояния = initial), state_version
+1, журнал очищается и содержит единственную запись о сбросе
(trigger: "api"|"event"). Повторная последовательность событий
начинается с sequence_number=1.

## 5. Транзакционность обновления

Порядок обработки события (process_event):
1. статус ACTIVE (иначе InvalidLifecycleTransition);
2. тип RuntimeEvent (InvalidEvent);
3. instrument_id (InstrumentMismatch);
4. дедуп event_id (DuplicateEvent);
5. непрерывность sequence_number (OutOfOrderEvent);
6. монотонность event_time (OutOfOrderEvent);
7. payload-схема типа (проверена ещё при сборке события);
8. исполнение ВСЕХ блоков (без коммита); любая ошибка —
   BlockExecutionError;
9. сборка НОВОГО RuntimeState (replace) → integrity_check →
   замена ссылки + запись журнала + state_version + 1.

Шаги 1–8 не изменяют состояние; коммит атомарен (шаг 9). Проверено
матричным тестом: после каждой контролируемой ошибки состояние
побитово равно исходному (test_h_safety.py::
test_every_controlled_error_leaves_state_unchanged).

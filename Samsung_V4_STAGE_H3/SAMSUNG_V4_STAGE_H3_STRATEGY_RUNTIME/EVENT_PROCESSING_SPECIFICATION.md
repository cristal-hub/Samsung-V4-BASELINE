# SAMSUNG V4 — STAGE H.3 (точечные корректировки H.3.1)
# EVENT PROCESSING SPECIFICATION
# Обработка событий Runtime (фактический код поставки)

> H.3.1 — точечные корректировки перед приёмкой. Изменения против
> исходного H.3 commit `bd6cd3b` помечены «[H.3.1]»: явная проверяемая
> привязка события к execution run; поток событий (stream_epoch) и
> формальная семантика сброса событийного потока.

## 1. Контракт события

Нормализованное событие — frozen dataclass `RuntimeEvent`
(strategy_runtime/events.py), сборка ТОЛЬКО через from_mapping
(fail-closed; частично валидное событие не существует).

| Поле | Требования |
|---|---|
| event_id | непустая строка ≤ 128 символов |
| event_type | запись RuntimeEventType (строка «чужого» типа отклоняется) |
| instrument_id | snake_case ^[a-z][a-z0-9_]{2,63}$ (паттерн H.2) |
| event_time | ISO-8601 UTC с суффиксом "Z" (require_iso_utc H.2) |
| sequence_number | целое ≥ 1; bool запрещён |
| payload | отображение; строго по схеме типа события |
| source | непустая строка ≤ 128 символов; identity ИСТОЧНИКА данных (метка фида; НЕ участвует в проверке прогона) |
| execution_run_id | [H.3.1] snake_case ^[a-z][a-z0-9_]{2,63}$; ЯВНАЯ проверяемая привязка события к execution run |
| stream_epoch | [H.3.1] целое ≥ 1; bool запрещён; принадлежность события потоку событий |

Разделение identity [H.3.1]: `execution_run_id` — идентичность
ПРОГОНА (проверяется экземпляром, см. §2 п. 4); `source` — отдельная
identity ИСТОЧНИКА ДАННЫХ (не проверяется на совпадение; сохранена
для трассировки происхождения события). Экземпляр принимает только
события СВОЕГО execution_run_id — событие одного прогона не
принимается экземпляром другого прогона даже при совпадающем
instrument_id.

### 1.1 Минимальный набор типов (ТЗ H.3 §6) и его обоснование

| Тип | Payload-схема | Назначение |
|---|---|---|
| MARKET_DATA_UPDATE | {"price": конечное число > 0} | нормализованный тик/котировка; покрывает виртуальный/paper контур |
| BAR_CLOSED | {"bar": {open, high, low, close, volume}} | закрытый бар; основной шаг исторического исполнения (прецедент Stage E) |
| SESSION_STARTED | {} (ровно) | детерминированная граница сессии без системного времени |
| SESSION_ENDED | {} (ровно) | закрытие сессии |
| RESET_REQUESTED | {} (ровно) | событийная форма управления жизненным циклом |

Обоснование: пара MARKET_DATA_UPDATE + BAR_CLOSED закрывает оба
будущих режима использования (исторический — BAR_CLOSED, виртуальный —
оба); SESSION_* дают детерминированные границы сессии; RESET_REQUESTED
позволяет управлять сбросом тем же событийным потоком. Торговых
событий (orders/fills) в H.3 НЕТ — исполнение вне скоупа этапа.

Расширяемость: новый тип = новая запись enum + payload-схема
(изменение контракта — явное и документированное); неизвестный тип
отклоняется InvalidEvent (молчаливого пропуска нет). stream_epoch и
execution_run_id — поля КОНВЕРТА события, а не payload: расширение
типов событий не требует их дублирования.

### 1.2 Payload-валидация

* неизвестные ключи запрещены (прецедент check_unknown_keys H.2);
* отсутствующие ключи запрещены;
* весь payload обязан быть безопасным JSON (NaN/Infinity/объекты —
  InvalidEvent);
* price: конечное число > 0 (bool запрещён);
* bar: OHLC-геометрия — high ≥ max(open, close), low ≤ min(open,
  close), high ≥ low; цены конечные > 0; volume конечный ≥ 0.
* [H.3.1] публичные функции validate_price_value/validate_bar_payload
  переиспользуются состоянием: last_price/last_bar в snapshot
  валидируются ТЕМИ ЖЕ правилами, что и источник значения.

## 2. Политики обработки (RuntimeInstance.process_event)

Обработка допускается ТОЛЬКО в статусе ACTIVE. Полный порядок
проверок (все fail-closed, до любого изменения состояния):

| # | Проверка | Ошибка | Политика |
|---|----------|--------|----------|
| 1 | статус ACTIVE | InvalidLifecycleTransition | события обрабатываются только активным экземпляром |
| 2 | тип RuntimeEvent | InvalidEvent | никаких «сырых» отображений |
| 3 | instrument_id совпадает | InstrumentMismatch | события чужого инструмента не обрабатываются |
| 4 | [H.3.1] execution_run_id совпадает | ExecutionRunMismatch | события чужого прогона не обрабатываются даже при совпадающем instrument_id |
| 5 | [H.3.1] stream_epoch == event_stream_epoch состояния | OutOfOrderEvent | событие устаревшего/опережающего потока не принимается (после сброса поток сменяется — §3) |
| 6 | event_id не обработан | DuplicateEvent | контроль повторной доставки: дедуп по ПОЛНОМУ множеству processed_event_ids текущего потока |
| 7 | sequence_number == prev + 1 | OutOfOrderEvent | непрерывная последовательность ВНУТРИ потока; первый event потока — 1; пропуски и «назад» запрещены |
| 8 | event_time ≥ prev_time | OutOfOrderEvent | контроль временного порядка; равенство допускается (тик и бар одного шага) |
| 9 | payload по схеме типа | InvalidEvent (на этапе сборки события) | строгие payload-схемы |
| 10 | сессия: SESSION_STARTED при открытой / SESSION_ENDED без открытой | InvalidEvent | детерминированная сессия-семантика |

### 2.1 Политика дубликатов (явная)

Повторная доставка event_id, уже присутствующего в
processed_event_ids ТЕКУЩЕГО потока, — DuplicateEvent, состояние не
меняется. Дедуп проверяется ПОСЛЕ проверки привязки прогона и потока
и ДО проверки последовательности: повтор обязан распознаваться как
дубликат независимо от заявленного sequence_number
(test_c_events.py::test_duplicate_check_precedes_sequence_check).

### 2.2 Политика повторной доставки после отказа

Отклонённое событие НЕ помечается обработанным и не изменяет
состояние: после устранения причины тот же event_id может быть
доставлен снова и будет обработан. Молчаливая потеря событий
исключена (test_c_events.py::test_redelivery_after_rejection_is_allowed).
Проверка привязки прогона/потока не «сжигает» событие: событие чужого
прогона, ошибочно доставленное не тому экземпляру, может быть
доставлено ПРАВИЛЬНОМУ экземпляру и будет обработано им.

### 2.3 События «задним числом»

Немонотонное event_time и нарушенная последовательность отклоняются
явно (OutOfOrderEvent) — события задним числом молча не принимаются
(ТЗ H.3 §6). [H.3.1] Событие устаревшего потока отклоняется по
stream_epoch независимо от sequence_number.

### 2.4 [H.3.1] Привязка к execution run (контролируемый отказ)

Тест ТЗ корректировок п. 3 (test_f_isolation.py::
test_event_of_one_run_not_accepted_by_other_run_instance): два
экземпляра SBER — Run A и Run B; событие с instrument_id=sber, но
execution_run_id=run_b передаётся экземпляру Run A —
ExecutionRunMismatch; state, trace и state_version экземпляра
ПОБИТОВО не изменены. Матрица fail-closed
(test_h_safety.py::test_every_controlled_error_leaves_state_unchanged)
включает ExecutionRunMismatch.

## 3. RESET_REQUESTED и поток событий [H.3.1]

При прохождении всех проверок (в т.ч. привязка прогона и ТЕКУЩИЙ
поток) событие выполняет контролируемый сброс
(STATE_AND_LIFECYCLE_SPECIFICATION §4): fresh-состояние, state_version
+ 1, статус RESET; запись {"kind": "reset", "trigger": "event",
"stream_epoch_after": <новый поток>, …} ДОБАВЛЯЕТСЯ В КОНЕЦ
append-only журнала — история ранее успешно обработанных событий
сохраняется, запись сброса становится последней (финальная
корректировка H.3.1). Результат:
EventProcessingResult(kind="reset", stream_epoch=<новый поток>).

ФОРМАЛЬНАЯ СЕМАНТИКА ПОТОКА СОБЫТИЙ (ТЗ корректировок п. 4):
* RESET_REQUESTED принадлежит СТАРОМУ потоку (его stream_epoch
  проверяется как у любого события) и ЗАВЕРШАЕТ его: сброс начинает
  НОВЫЙ поток event_stream_epoch + 1;
* курсор последовательности перезапускается: первое событие нового
  потока обязано иметь sequence_number == 1 (events_processed/
  processed_event_ids/last_event обнулены вместе с накопленным
  состоянием);
* ПОВТОРНАЯ доставка того же RESET_REQUESTED: (а) сразу после сброса —
  InvalidLifecycleTransition (обработка только в ACTIVE); (б) после
  initialize()+start() — OutOfOrderEvent по stream_epoch (событие
  старого потока). «Обход» через повторную доставку невозможен;
* события старого потока (люые) после сброса отклоняются по
  stream_epoch независимо от sequence_number — неоднозначность между
  старой и новой последовательностью исключена;
* тесты: test_c_events.py::test_reset_requested_event_performs_controlled_reset,
  test_c_events.py::test_reset_requested_preserves_trace_history_and_appends_reset_record,
  test_c_events.py::test_duplicate_reset_requested_rejected_no_bypass,
  test_c_events.py::test_stale_and_future_stream_events_rejected,
  test_b_lifecycle.py::test_reset_status_and_reinitialization,
  test_b_lifecycle.py::test_api_reset_preserves_trace_history_and_appends_reset_record,
  test_g_determinism.py::test_replay_after_reset_matches_fresh_run,
  test_g_determinism.py::
  test_replay_with_reset_is_deterministic_including_epoch.

Детерминизм потока: epoch — детерминированная функция
последовательности сбросов; никаких системных часов и случайности.
API-reset() и RESET_REQUESTED меняют поток одинаково.

## 4. Исполнение блоков

Определение перебирается В ПОРЯДКЕ ОБЪЯВЛЕНИЯ БЛОКОВ (детерминизм).
Каждому блоку передаётся BlockExecutionContext: block_instance (H.2),
role, params ЭТОГО экземпляра (из валидированного профиля, ключи
"<instance_id>.<param>"; параметры уровня definition блокам не
передаются), текущее событие, текущее блоковое состояние
(read-only).

Требования к результату (BlockExecutionResult):
* тип ровно BlockExecutionResult;
* ключи outputs == заявленные executor.outputs;
* outputs и next_state — безопасный JSON;
* stateful: next_state обязателен; stateless: next_state == None.

Любое нарушение — BlockExecutionError. Исполнение транзакционно:
ошибка любого блока отменяет ВСЁ обновление состояния события.

## 5. Фиксация (коммит) и журнал

После успешного исполнения всех блоков собирается НОВЫЙ RuntimeState:
* block_updates применяются (deep_freeze);
* курсор: last_event = {event_id, event_type, event_time,
  sequence_number, source}; events_processed += 1;
* processed_event_ids ∪ {event_id};
* event_stream_epoch сохраняется (событие обрабатывается в текущем
  потоке) [H.3.1];
* session_open / last_price / last_bar — по типу события;
* state_version + 1 → integrity_check → замена ссылки.

Журнал исполнения (execution_trace) — append-only кортеж замороженных
записей (глубокая заморозка каждой записи — deep_freeze; финальная
корректировка H.3.1 реализует контракт буквально):

```
{"kind": "event", "event_id", "event_type", "sequence_number",
 "event_time", "source", "stream_epoch", "state_version_after",
 "block_outputs"}
```

Запись сброса (ДОБАВЛЯЕТСЯ В КОНЕЦ журнала — ни API reset(), ни
RESET_REQUESTED не заменяют и не очищают журнал; история ранее
успешно обработанных событий сохраняется, запись сброса — последняя;
initialize()/restore журнал не очищают):

```
{"kind": "reset", "trigger": "api"|"event", ["event_id",
 "sequence_number"], "state_version_after", "stream_epoch_after"}
```

[H.3.1] В записях журнала отражён поток событий (stream_epoch /
stream_epoch_after) — поток, в котором обработано событие или начат
сбросом. В записях нет системного времени и случайности — все метки
из контракта события (проверено test_g_determinism.py::
test_no_hidden_nondeterminism_sources_in_trace).

Неизменяемость журнала (финальная корректировка H.3.1): кортеж и
каждая запись глубоко заморожены — попытка изменить журнал, запись
или вложенные block_outputs через execution_trace() отклоняется
TypeError/AttributeError; повторное получение журнала и ранее
выданные представления никогда не позволяют изменить внутренний
журнал (проверено test_b_lifecycle.py::
test_execution_trace_returns_deeply_immutable_journal).

## 6. Детерминизм

* порядок блоков — по definition; порядок событий — по потоку
  (sequence контролируется; поток — stream_epoch);
* никаких обращений к системным часам, случайности, окружению и сети
  внутри Runtime (проверено AST-тестами test_h_safety.py);
* state payload не содержит runtime_instance_id — случайные
  идентификаторы не влияют на вычисление (ТЗ §9); event_stream_epoch
  СОДЕРЖИТСЯ в payload: номер потока — детерминированная функция
  последовательности сбросов [H.3.1];
* одинаковые (Definition, Profile, начальное состояние,
  последовательность событий, порядок) → побитово одинаковые
  состояние, результаты и trace (test_g_determinism.py).

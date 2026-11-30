# SAMSUNG V4 — STAGE H.3 — EVENT PROCESSING SPECIFICATION
# Обработка событий Runtime (фактический код поставки)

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
| source | непустая строка ≤ 128 символов (identity источника/прогона) |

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
отклоняется InvalidEvent (молчаливого пропуска нет).

### 1.2 Payload-валидация

* неизвестные ключи запрещены (прецедент check_unknown_keys H.2);
* отсутствующие ключи запрещены;
* весь payload обязан быть безопасным JSON (NaN/Infinity/объекты —
  InvalidEvent);
* price: конечное число > 0 (bool запрещён);
* bar: OHLC-геометрия — high ≥ max(open, close), low ≤ min(open,
  close), high ≥ low; цены конечные > 0; volume конечный ≥ 0.

## 2. Политики обработки (RuntimeInstance.process_event)

Обработка допускается ТОЛЬКО в статусе ACTIVE. Полный порядок
проверок (все fail-closed, до любого изменения состояния):

| # | Проверка | Ошибка | Политика |
|---|----------|--------|----------|
| 1 | статус ACTIVE | InvalidLifecycleTransition | события обрабатываются только активным экземпляром |
| 2 | тип RuntimeEvent | InvalidEvent | никаких «сырых» отображений |
| 3 | instrument_id совпадает | InstrumentMismatch | события чужого инструмента не обрабатываются |
| 4 | event_id не обработан | DuplicateEvent | контроль повторной доставки: дедуп по ПОЛНОМУ множеству processed_event_ids |
| 5 | sequence_number == prev + 1 | OutOfOrderEvent | непрерывная последовательность; первый event — 1; пропуски и «назад» запрещены |
| 6 | event_time ≥ prev_time | OutOfOrderEvent | контроль временного порядка; равенство допускается (тик и бар одного шага) |
| 7 | payload по схеме типа | InvalidEvent (на этапе сборки события) | строгие payload-схемы |
| 8 | сессия: SESSION_STARTED при открытой / SESSION_ENDED без открытой | InvalidEvent | детерминированная сессия-семантика |

### 2.1 Политика дубликатов (явная)

Повторная доставка event_id, уже присутствующего в
processed_event_ids, — DuplicateEvent, состояние не меняется. Дедуп
проверяется ДО проверки последовательности: повтор обязан
распознаваться как дубликат независимо от заявленного
sequence_number (test_c_events.py::
test_duplicate_check_precedes_sequence_check).

### 2.2 Политика повторной доставки после отказа

Отклонённое событие НЕ помечается обработанным и не изменяет
состояние: после устранения причины тот же event_id может быть
доставлен снова и будет обработан. Молчаливая потеря событий
исключена (test_c_events.py::test_redelivery_after_rejection_is_allowed).

### 2.3 События «задним числом»

Немонотонное event_time и нарушенная последовательность отклоняются
явно (OutOfOrderEvent) — события задним числом молча не принимаются
(ТЗ H.3 §6).

## 3. RESET_REQUESTED

При прохождении всех проверок (в т.ч. сессия не важна) событие
выполняет контролируемый сброс (см. STATE_AND_LIFECYCLE_SPECIFICATION
§4): fresh-состояние, state_version + 1, статус RESET, журнал с
единственной записью {"kind": "reset", "trigger": "event", …}.
Результат: EventProcessingResult(kind="reset").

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
* session_open / last_price / last_bar — по типу события;
* state_version + 1 → integrity_check → замена ссылки.

Журнал исполнения (execution_trace) — append-only кортеж замороженных
записей:

```
{"kind": "event", "event_id", "event_type", "sequence_number",
 "event_time", "source", "state_version_after", "block_outputs"}
```

В записи нет системного времени и случайности — все метки из контракта
события (проверено test_g_determinism.py::
test_no_hidden_nondeterminism_sources_in_trace).

## 6. Детерминизм

* порядок блоков — по definition; порядок событий — по потоку
  (sequence контролируется);
* никаких обращений к системным часам, случайности, окружению и сети
  внутри Runtime (проверено AST-тестами test_h_safety.py);
* state payload не содержит runtime_instance_id — случайные
  идентификаторы не влияют на вычисление (ТЗ §9);
* одинаковые (Definition, Profile, начальное состояние,
  последовательность событий, порядок) → побитово одинаковые
  состояние, результаты и trace (test_g_determinism.py).

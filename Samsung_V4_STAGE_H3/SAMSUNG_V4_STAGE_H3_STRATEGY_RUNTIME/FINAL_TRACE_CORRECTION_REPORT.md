# SAMSUNG V4 — STAGE H.3.1 — FINAL TRACE CONTRACT CORRECTION REPORT
# Отчёт о финальной корректировке контракта журнала исполнения
# (ТЗ «H.3.1 — FINAL TRACE CONTRACT CORRECTION»)

## 0. Идентификация

| Объект | Значение |
|---|---|
| Корректируемая поставка | H.3 Strategy Runtime + точечные корректировки H.3.1 (рабочее состояние пакета TARGETED CORRECTIONS; исходная база — commit `bd6cd3b74e61382cfb2e6247a3d120a2f555c0e4`) |
| Принятая база | `Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED`, integration commit `4df57c1b0e5f3d2f126aa4f35f2826d93f0153bb` — **НЕ изменена** (доказательство — PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt, §5) |
| Характер работ | ТОЛЬКО финальная точечная корректировка контракта журнала (`execution_trace`) + необходимые тесты/документация; не новый этап, не перепроектирование Runtime |
| Результат | 150 тестов H.3 (было 146) — зелёные на Python 3.11.6 и 3.12.16; регрессия базы без изменений (159+1 / 58 / 30 на обоих интерпретаторах) |

## 1. Обнаруженное несоответствие (независимый аудит)

В исходном H.3 (и, наследованно, в точечных корректировках H.3.1)
методы `reset()` и `_process_reset_event()`
(`strategy_runtime/instance.py`) присваивали `self._trace` НОВЫЙ
кортеж из одной записи о сбросе:

```
self._trace = ({"kind": "reset", ...},)   # ПРЕЖНЯЯ реализация: ЗАМЕНА
```

При этом контракт `execution_trace()` описывает журнал исполнения как
**append-only** (EVENT_PROCESSING_SPECIFICATION.md §5: «append-only
кортеж замороженных записей»). Замена всего журнала одной записью
нарушает контракт: история ранее успешно обработанных событий
уничтожалась при каждом сбросе. Дополнительно записи хранились как
обычные изменяемые dict: возвращённый `execution_trace()` делился с
внутренним журналом ссылками на элементы, поэтому мутация полученного
значения искажала внутренний журнал (несоответствие требованию
«повторное получение trace не позволяет изменить внутренний журнал»).

## 2. Принятая семантика журнала (решение)

`execution_trace()` — append-only журнал исполнения **весь срок жизни
объекта RuntimeInstance**:

1. Записи только ДОБАВЛЯЮТСЯ В КОНЕЦ. Никакая операция (API `reset()`,
   `RESET_REQUESTED`, `initialize()`, `restore_snapshot()`) не удаляет
   и не переписывает записи.
2. Сброс (обе формы) добавляет запись `{"kind": "reset", ...}` В КОНЕЦ
   журнала; история ранее успешно обработанных событий сохраняется;
   запись сброса становится последней.
3. Журнал переживает `initialize()` из RESET (обязательный выход из
   RESET по таблице переходов) и `restore_snapshot()`: без этого
   «сохранение» истории при сбросе было бы иллюзорным — штатное
   продолжение (RESET → initialize() → start()) уничтожило бы её
   следующим переходом, а записи сброса не участвовали бы в replay
   (требование 6 ТЗ). Записи нового потока следуют за историей
   прежнего потока и записью сброса; принадлежность потока
   однозначна по `stream_epoch` (события) / `stream_epoch_after`
   (сброс). Семантика FSM (таблица переходов), RuntimeState,
   event_stream_epoch и snapshot при этом НЕ изменены.
4. `restore_snapshot()` журнал не очищает: restore направлен в заранее
   подготовленный INITIALIZED-экземпляр, журнал которого в штатном
   потоке подготовки пуст по построению; записи, существовавшие у
   объекта до restore (например, после цикла сброса), сохраняются —
   журнал продолжает отражать всё исполнение ДАННОГО объекта.
   Политика restore (допустимые статусы snapshot, неизменность
   lifecycle) не менялась.
5. Каждая запись замораживается (deep_freeze) ДО помещения в журнал:
   внутренний журнал и все возвращённые представления глубоко
   неизменяемы; журнал продляется только конкатенацией нового кортежа.

## 3. Перечень изменённых файлов (точечность изменений)

Изменения ТОЛЬКО внутри папки поставки
`Samsung_V4_STAGE_H3/SAMSUNG_V4_STAGE_H3_STRATEGY_RUNTIME`;
файлы предыдущих этапов не изменены (PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt §5).

**Исходный код (2 файла):**
* `strategy_runtime/instance.py`:
  - `reset()` — запись сброса добавляется В КОНЕЦ журнала через новый
    метод `_append_trace_record()` (замена журнала устранена);
  - `_process_reset_event()` — то же (trigger="event");
  - `initialize()` — удалена очистка `self._trace = ()`; из CREATED
    журнал пуст по построению, из RESET — сохраняется;
  - `restore_snapshot()` — удалена очистка журнала (append-only);
  - новый метод `_append_trace_record()`: единственный способ
    изменения журнала — конкатенация `self._trace + (deep_freeze(record),)`;
  - `execution_trace()` — документирован и реализован контракт
    «append-only кортеж замороженных записей»;
  - шапка модуля: контракт журнала зафиксирован явно.
* `strategy_runtime/lifecycle.py`: шапка-документация операций
  initialize/reset приведена в соответствие (журнал не очищается,
  запись сброса добавляется в конец). Логика/таблица переходов
  НЕ изменены.

**Тесты (4 файла изменены, +4 новых теста):**
* `tests/test_b_lifecycle.py`: `test_reset_status_and_reinitialization`
  обновлён (после сброса: история + запись сброса последняя; после
  initialize — журнал сохранён; после события нового потока —
  дополнен); НОВЫЕ `test_api_reset_preserves_trace_history_and_appends_reset_record`
  (несколько событий → API reset: история побитово сохранена, reset —
  последняя, журнал переживает initialize и продолжается) и
  `test_execution_trace_returns_deeply_immutable_journal`
  (требования 3-4: TypeError на запись в кортеж/запись/вложенность;
  повторное получение не меняет внутренний журнал; ранее выданное
  представление не стареет);
* `tests/test_c_events.py`: `test_reset_requested_event_performs_controlled_reset`
  обновлён (история + запись сброса последняя + продолжение журнала);
  НОВЫЙ `test_reset_requested_preserves_trace_history_and_appends_reset_record`
  (несколько событий → RESET_REQUESTED: то же, trigger="event");
* `tests/test_d_state.py`: НОВЫЙ `test_restore_preserves_append_only_journal`
  (restore не очищает журнал; журнал продолжает дополняться);
* `tests/test_g_determinism.py`: helper `_trace_content` заменён на
  `_trace_content_of_current_epoch` (сегмент текущего потока —
  принадлежность записей потоку однозначна по stream_epoch);
  `test_replay_after_reset_matches_fresh_run` — сравнение вычислительного
  контента по СЕГМЕНТУ ТЕКУЩЕГО потока + явная проверка структуры
  журнала (5 событий + reset + 5 событий); `test_replay_with_reset_is_deterministic_including_epoch`
  расширен побитовым сравнением ПОЛНЫХ журналов двух экземпляров,
  исполнивших одинаковую последовательность операций (11 записей:
  история epoch 1 + запись сброса + события epoch 2) — требование 6.

**Документация (8 файлов):** README_STAGE_H3.md,
ARCHITECTURE_REPORT.md, RUNTIME_API_SPECIFICATION.md,
STATE_AND_LIFECYCLE_SPECIFICATION.md,
EVENT_PROCESSING_SPECIFICATION.md,
ISOLATION_AND_DETERMINISM_TEST_REPORT.md, COMPATIBILITY_REPORT.md,
TEST_RUN_INSTRUCTIONS.md — контракт журнала, таблица переходов,
разделы reset/restore/детерминизм приведены в соответствие с
реализацией; счётчики тестов обновлены (150).

**Новые файлы (2):** FINAL_TRACE_CORRECTION_REPORT.md (этот отчёт),
TEST_RESULTS_H3_1_FINAL_TRACE.txt (полные протоколы прогонов).
**Пересчитаны:** SHA256_MANIFEST.txt,
PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt (шапка + §5 повторной
проверки).

## 4. Соответствие требованиям ТЗ

| Требование ТЗ | Реализация | Тесты |
|---|---|---|
| 1. Сохранить историю ранее успешно обработанных событий при API reset() и RESET_REQUESTED | запись сброса добавляется, журнал не заменяется (instance.py `_append_trace_record`) | test_b_lifecycle.py::test_api_reset_preserves_trace_history_and_appends_reset_record; test_c_events.py::test_reset_requested_preserves_trace_history_and_appends_reset_record; обновлённые test_reset_status_and_reinitialization / test_reset_requested_event_performs_controlled_reset |
| 2. Добавлять запись о сбросе в конец журнала, не заменяя предыдущие записи | то же; порядок записей [event…, reset] проверяется явно (`trace[-1]["kind"] == "reset"`) | те же |
| 3. Сохранить неизменяемость возвращаемого execution_trace() | кортеж + deep_freeze каждой записи (mappingproxy/FrozenList/tuple на всех уровнях) | test_b_lifecycle.py::test_execution_trace_returns_deeply_immutable_journal |
| 4. Повторное получение trace не позволяет изменить внутренний журнал | записи заморожены до помещения в журнал; журнал продляется только конкатенацией; ранее выданные представления не меняются | то же (TypeError на все попытки записи; равенство повторного получения; сохранность представления после reset) |
| 5. Тесты: несколько событий → API reset(); отдельный тест с RESET_REQUESTED; предыдущие записи сохранены, reset — последняя | 2 новых целевых теста (+ обновлённые 2 существующих с продолжением журнала после initialize) | см. п.1/2 |
| 6. Replay остаётся детерминированным с учётом записей reset | побитовое сравнение полных журналов двух экземпляров с одинаковой последовательностью операций (включая reset); структура журнала 5+1+5 | test_g_determinism.py::test_replay_with_reset_is_deterministic_including_epoch (расширен); test_replay_after_reset_matches_fresh_run (обновлён) |

## 5. Что НЕ изменено (границы корректировки)

* Семантика RuntimeState (`state.py` не изменён), lifecycle FSM
  (таблица переходов, статусы, предусловия — без изменений),
  event_stream_epoch (+1 при каждом сбросе, как было), snapshot/restore
  политика (допустимые статусы, целевой статус, неизменность lifecycle).
* Форматы записей журнала (поля event/reset-записи) — без изменений;
  изменён только способ помещения записи в журнал (append вместо
  replace) и представление (заморозка).
* Событийный контракт (`events.py`), Manager (`manager.py`), блоки
  (`blocks.py`), identity (`identity.py`), persistence (`persistence.py`)
  — не изменены.
* `runtime_test_blocks/` — не изменены.
* Ни сети, ни брокеров, ни ордеров, ни LIVE, ни FORCE_TRADE, ни
  торговой логики, ни изменений предыдущих этапов.

## 6. Верификация

Полные протоколы — TEST_RESULTS_H3_1_FINAL_TRACE.txt:

| Набор | 3.11.6 | 3.12.16 |
|---|---|---|
| H.3 (эта поставка) | 150 passed | 150 passed |
| H.2 (принятая база) | 159 passed, 1 skipped | 159 passed, 1 skipped |
| H.2.1 | 58 passed | 58 passed |
| H.2.1.1 | 30 passed | 30 passed |

Неизменность предыдущих этапов: все 66 файлов базы совпадают с
контрольным списком (0 расхождений); манифесты H.2.1 (25 записей) и
H.2.1.1 (11 записей) — все OK; якоря интеграции подтверждены гейтом
conftest при каждом прогоне. Детально —
PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt §5.

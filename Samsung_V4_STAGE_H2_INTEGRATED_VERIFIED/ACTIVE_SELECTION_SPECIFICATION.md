# SAMSUNG V4 — STAGE H.2 — ACTIVE SELECTION SPECIFICATION

Спецификация механизма назначения активного профиля. Реализация:
`active_selection/model.py`, `active_selection/log.py`,
`active_selection/manager.py`. Пример поставки:
`examples/active_selection_examples.jsonl`.

## 1. Границы этапа (ТЗ §8)

Реализован ТОЛЬКО режим `MANUAL`. ADAPTIVE selection, автоматическое
переключение, Market Context Engine, Instrument Analyzer, Market
Scanner, Portfolio Manager — СОЗНАТЕЛЬНО НЕ РЕАЛИЗОВАНЫ (последующие
этапы); контракт записи уже содержит поле `selection_mode`, поэтому
расширение не потребует переписывания формата (значение `ADAPTIVE`
в записи отклоняется с явным сообщением — тест).

## 2. Запись назначения (active_selection_v1)

| Поле | Правила |
|---|---|
| `schema_version` | ровно `active_selection_v1` |
| `selection_id` | `SEL-<номер>`, монотонная нумерация журнала (SEL-000001, …); конфликт нумерации — ошибка |
| `selection_mode` | ровно `MANUAL` в H.2 |
| `strategy_id` + `strategy_version` | существуют в DefinitionStore (точная версия) |
| `profile_id` + `profile_version` | существуют в ProfileStore (точная версия) и привязаны к той же стратегии/версии |
| `scope` | `{"scope_type": "GLOBAL"}` или `{"scope_type": "INSTRUMENT", "figi", "ticker"}` (оба поля непустые); GLOBAL с figi/ticker — ошибка; неизвестный scope_type — ошибка |
| `profile_hash` | profile_hash профиля (метаданные исключены) |
| `profile_content_sha256` | content_sha256 документа профиля (целостность активируемого артефакта) |
| `config_hash` | ПЕРЕСЧИТАН Stage A в момент активации (не принят «на вере») |
| `activated_at_utc` | ISO-8601 UTC; **МЕТАДАННЫЕ** (в identity не входит: тест — два назначения в разное время дают одинаковый config_hash) |
| `activated_by` | `manual` |

Запись иммутабельна (frozen + scope-защита); `as_dict()` отдаёт копию.

## 3. Полный fail-closed контур активации (порядок фиксирован)

`ActiveSelectionManager.activate(...)`:
1. strategy_id + strategy_version существуют в DefinitionStore
   (неизвестная стратегия/версия → `SelectionError`);
2. (profile_id, profile_version) существуют в ProfileStore (неизвестный
   профиль/версия → `SelectionError`);
3. профиль ПОЛНОСТЬЮ валидируется против definition и реестра ЗАНОВО
   в момент активации (значения — публичный API Stage A): несоответствие
   версии, неизвестные/отсутствующие/невалидные параметры → отказ;
4. scope нормализуется и валидируется;
5. config_hash вычисляется Stage A по нормализованным параметрам;
6. запись иммутабельно добавляется в append-only журнал (монотонный
   selection_id).

Ошибки слоёв хранения оборачиваются в `SelectionError` — контракт слоя
назначения единый, причина сохранена в тексте и `__cause__`.

## 4. Разрешение текущего назначения (ТЗ §8 п.6)

`current_for_instrument(figi, ticker)`:
1. последняя запись `INSTRUMENT` с точным совпадением (figi, ticker);
2. иначе последняя `GLOBAL` запись;
3. иначе `NoActiveSelectionError` — **отсутствие корректного назначения
   НЕ приводит к выбору случайного профиля** (ТЗ §8 п.7; тест).

`current_global()` — последнее GLOBAL; `history()` — полная история в
порядке назначений; `history_for_instrument(figi, ticker)` — история
инструмента. Независимость назначений разных инструментов — тест
(override по инструменту не отменяется поздним GLOBAL; другие
инструменты получают GLOBAL fallback, не «чужой» override).

## 5. История переключений (ТЗ §8 п.5)

Неизменяемые записи выбора: append-only `SelectionLog`; каждая запись
номеруется монотонно; удаление/перезапись не предусмотрены API.
Файловое хранение `SelectionLogStore` — write-once (по файлу
`SEL-XXXXXX.selection.json` в СУЩЕСТВУЮЩЕМ каталоге; перезапись
запрещена; атомарная запись; каталог не создаётся молча — прецедент
sidecar G.2). `load_all()` восстанавливает журнал с проверкой
content_sha256 КАЖДОЙ записи.

## 6. Совместимость с будущими этапами

* `selection_mode` — готов к ADAPTIVE без смены формата;
* scope GLOBAL/INSTRUMENT — готов к мульти-инструментальной платформе
  (ТЗ §14: одна стратегия может иметь несколько профилей, разные
  инструменты — разные назначения; тест фиксирует независимость);
* привязка активации к (definition_sha256 через профиль,
  profile_hash, config_hash) — прямая заготовка для identity v2 прогона
  H.4 (ResearchRunSpec v2 сможет ссылаться на запись выбора);
* записи выбора НЕ изменяют G.2 Identity Sidecar v1 (новый слой).

## 7. Чего H.2 сознательно НЕ делает

* не выбирает профиль сам (никакого «умолчания по умолчанию»);
* не активирует торговый контур (activation_mode паспорта всегда
  REGRESSION_ONLY; hot-reload отсутствует — семантика Stage G
  сохраняется: назначение применяется к НОВЫМ решениям после явной
  активации);
* не реализует ADAPTIVE/Selector/Context/Scanner/Portfolio.

# SAMSUNG V4 — STAGE H.3 (точечные корректировки H.3.1) — ARCHITECTURE REPORT
# STRATEGY RUNTIME — архитектура исполнения стратегических определений

Документ соответствует фактическому коду поставки (ТЗ H.3 §16.17:
«Документация соответствует реальному коду»). Все ссылки на классы и
методы проверены по файлам поставки.

> [H.3.1] Дополнение — точечные корректировки перед приёмкой (см. §7):
> модель жизненного цикла НЕ изменялась; усилены restore_snapshot
> (политика lifecycle_status), целостность RuntimeState, контракт
> события (execution_run_id, stream_epoch) и семантика RESET_REQUESTED.

## 1. Архитектурный план (ТЗ H.3 §17.5)

H.3 — инфраструктурный слой между принятыми контрактами H.2
(Definition / Parameter Profile / Strategy Passport / Block Registry)
и будущими контурами исполнения (Historical Execution и
Virtual/Paper Execution — ТЗ H.3 §2). Один Runtime, один контракт
событий; различаются источники событий и внешние адаптеры, а НЕ
стратегическая логика. Брокерское исполнение в H.3 не реализуется.

Принципы, унаследованные из принятой архитектуры (H.1/H.1.1):

* один Runtime для многих стратегий; изолированный экземпляр на
  (instrument, strategy, params) — TARGET_ARCHITECTURE §1 слой 5;
* состояние привязано к идентичности, «подсматривание» чужого
  состояния невозможно (прецедент Stage B StateConfigMismatchError);
* детерминизм: никаких системных часов, случайности и внешних данных
  внутри логики исполнения (прецедент Stage E engine);
* fail-closed: частично валидных артефактов не существует
  (прецедент H.2 validators).

## 2. Компонентная модель и границы ответственности

```
принятый слой H.2 (НЕ изменяется)
├── strategy_definitions.DefinitionDocument   — структура стратегии
├── parameter_profiles.ParameterProfile       — значения параметров
├── strategy_passports.StrategyPassport       — identity-паспорт
└── block_registry.BlockRegistry              — спецификации блоков
                     │
                     ▼ (только чтение, без дублирования)
Stage H.3 — Strategy Runtime
┌──────────────────────────────────────────────────────────────────┐
│ RuntimeManager                                                   │
│   • create_instance: паспорт+профиль+исполнимость+identity       │
│   • реестр экземпляров, поиск, terminate, изолированный reset    │
│   • НЕТ торговой логики и НЕТ общего изменяемого состояния       │
└───────────────┬──────────────────────────────────────────────────┘
                │ владеет
                ▼
┌──────────────────────────────────────────────────────────────────┐
│ RuntimeInstance (на (instrument, run, definition, profile))       │
│   • identity (иммутабельная) + lifecycle_status + state_version  │
│   • process_event: транзакционная обработка, журнал (trace)      │
│   • snapshot()/restore_snapshot(): read-only / fail-closed       │
│   • изменяемое состояние ТОЛЬКО внутри экземпляра                │
└───────┬──────────────────────────────┬───────────────────────────┘
        │                              │
        ▼                              ▼
┌───────────────────────┐   ┌─────────────────────────────────────┐
│ ExecutiveBlockRegistry│   │ RuntimeState (frozen dataclass)     │
│ реализации блоков,    │   │ версия, курсор событий, session,    │
│ совместимость со      │   │ блоковые состояния, обработанные    │
│ спецификациями        │   │ event_id; обновления = НОВЫЙ объект │
└───────────┬───────────┘   └─────────────────────────────────────┘
            │ исполняют
            ▼
┌──────────────────────────────────────────────────────────────────┐
│ BlockExecutor (реализации): чистые детерминированные функции      │
│ вход: BlockExecutionContext(block_instance, role, params, event,  │
│ state); выход: BlockExecutionResult(outputs, next_state)          │
└──────────────────────────────────────────────────────────────────┘
```

## 3. Создаваемые файлы (полный список, ТЗ H.3 §17.6)

| Файл | Назначение |
|---|---|
| `strategy_runtime/__init__.py` | публичный API Stage H.3 |
| `strategy_runtime/errors.py` | иерархия ошибок (минимум ТЗ §10 + 1 расширение) |
| `strategy_runtime/identity.py` | RuntimeInstanceIdentity, генераторы id |
| `strategy_runtime/lifecycle.py` | LifecycleStatus + таблица переходов |
| `strategy_runtime/events.py` | RuntimeEventType, RuntimeEvent, payload-схемы |
| `strategy_runtime/state.py` | RuntimeState (frozen), snapshot-конверт |
| `strategy_runtime/blocks.py` | BlockExecutor/Context/Result, ExecutiveBlockRegistry |
| `strategy_runtime/instance.py` | RuntimeInstance — ядро исполнения |
| `strategy_runtime/manager.py` | RuntimeManager |
| `strategy_runtime/persistence.py` | SnapshotStore (write-once адаптер) |
| `runtime_test_blocks/__init__.py` | экспорт тестовых блоков |
| `runtime_test_blocks/technical.py` | 3 нейтральных технических блока |
| `runtime_test_blocks/data/runtime_test_fixture_catalog_v1.json` | fixture-каталог (catalog_kind=test_fixtures) |
| `tests/*` (9 файлов + conftest + 2 вспомогательных) | 150 тестов |
| 11 документов поставки | см. README §2 |

ИЗМЕНЯЕМЫЕ ФАЙЛЫ ПРЕДЫДУЩИХ ЭТАПОВ: ОТСУТСТВУЮТ (доказательство —
PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt).

## 4. Публичные API и контракты (ТЗ H.3 §17.7)

### RuntimeManager
* `create_instance(*, definition, profile, passport, specification_registry, executive_registry, instrument_id, execution_run_id, runtime_instance_id=None) -> RuntimeInstance`
* `get / require / find(execution_run_id=…, instrument_id=…) / instances / count`
* `process_event(runtime_instance_id, event)`; `reset_instance(id)`; `terminate(id)`
* `id_generator` — программная инъекция (uuid4 по умолчанию;
  SequentialIdGenerator для воспроизводимых тестов).

### RuntimeInstance
* lifecycle: `initialize() start() pause() resume() complete() fail(reason) reset()`
* исполнение: `process_event(event) -> EventProcessingResult`
* состояние: `snapshot() restore_snapshot(envelope) state_payload()
  state_sha256() execution_trace()`
* чтение: `identity, runtime_instance_id, instrument_id, execution_run_id,
  strategy_id, definition_hash, profile_hash, config_hash, definition,
  passport, lifecycle_status, state_version, fail_reason`

### ExecutiveBlockRegistry
* `register(executor, *, specification_registry)`; `get/require/registered_keys/count`

### SnapshotStore
* `save(instance) -> path`; `load(runtime_instance_id) -> envelope`; `has(id)`

### Соглашение об интеграции
Runtime импортирует принятые модули H.2 из корня интегрированной базы,
добавляемого в `sys.path` детерминированным поиском предков
(см. tests/conftest.py и COMPATIBILITY_REPORT.md §3). Ссылки на
Stage A (валидация значений параметров, config_hash) остаются ВНУТРИ
принятого кода H.2 — H.3 их не дублирует и не заменяет.

## 5. Ключевые проектные решения (и их обоснование)

| Решение | Обоснование |
|---|---|
| RuntimeState — frozen dataclass; любое обновление возвращает НОВЫЙ объект | Транзакционность гарантируется СТРУКТУРОЙ: отклонённое событие физически не может оставить частичное изменение |
| state_version — монотонный аудит-счётчик (+1 на каждое зафиксированное обновление, init и reset) | ТЗ §7.2 версионирование; монотонность не даёт «переписать историю» состояния |
| RESET — самостоятельный статус, выход только через initialize() | ТЗ §5 перечисляет RESET как состояние; фиксирует факт сброса в жизненном цикле; состояние после RESET отличается от INITIALIZED только происхождением, инвариант «состояние ↔ статус» остаётся проверяемым |
| Dedup по event_id проверяется ДО проверки последовательности | Повторная доставка обязана распознаваться как дубликат независимо от заявленного sequence_number |
| Отклонённое событие НЕ помечается обработанным | Политика повторной доставки: после устранения причины тот же event_id может быть доставлен снова; молчаливая потеря событий запрещена |
| runtime_instance_id не входит в state payload | ТЗ §9: случайная генерация идентификаторов не влияет на стратегическое вычисление |
| Restore = повторное создание экземпляра с ТОЙ ЖЕ явной runtime_instance_id | Восстановление «в чужую» identity запрещено (StateIntegrityError); полный конверт identity проверяется целиком |
| ExecutiveBlockRegistry отделён от BlockRegistry H.2 | Наличие спецификации ≠ исполняемость (ТЗ §8); SPECIFIED ONLY физически не могут получить реализацию |
| Персистентность — минимальный write-once адаптер поверх validators.persistence H.2 | Достаточно для проверки сериализации/целостности/безопасной загрузки (ТЗ §12); полноценная БД не входит в этап |
| 3 fixture-блока с catalog_kind=test_fixtures, fixture=True, allow_fixtures=True | Тестовые каталоги не смешиваются с рабочими (прецедент H.2); начальный каталог 31 блока не изменяется |
| [H.3.1] restore_snapshot: цель — только INITIALIZED; статусы-источники INITIALIZED/ACTIVE/PAUSED | FAILED/COMPLETED — терминальные: восстановление их состояния позволило бы продолжить исполнение в обход терминального решения; RESET-снимок не содержит накопленного исполнения; единственный выход из RESET (initialize()) отбросил бы восстановленное состояние — restore в RESET запрещён как некогерентный; restore не изменяет lifecycle (никаких неявных переходов) |
| [H.3.1] Событие несёт execution_run_id и stream_epoch | Привязка события к прогону проверяема на уровне контракта (событие одного прогона не принимается экземпляром другого даже при совпадающем инструменте); поток событий (epoch) устраняет неоднозначность «старой»/«новой» последовательности после сброса — событие старого потока отклоняется даже с «правильным» sequence_number |
| [H.3.1] event_stream_epoch входит в state payload (schema v2) | Номер потока — детерминированная функция последовательности сбросов; как и state_version, аудиторский монотонный счётчик; формат помечен v2 без автоматической миграции (fail-closed) |

## 6. Архитектурные проблемы

BLOCKER не обнаружен. Замечание (не является blocker, зафиксировано
честно, ТЗ H.3 §19): обработка «исторических» серий событий будущего
Historical Engine потребует уровня адаптера, который превращает
свечи Stage E в нормализованные события (BAR_CLOSED и т.д.). Точка
расширения заложена (контракт RuntimeEvent + source identity), но сам
адаптер — за границами H.3 (создание торговых/данных конвейеров
запрещено ТЗ §14 «массовые загрузки исторических данных»). После
[H.3.1] контракт события дополнительно несёт execution_run_id и
stream_epoch: адаптер будущего этапа обязан проставлять их явно
(привязка к прогону и потоку) — контракту это только усиливает
изолированность и воспроизводимость.

## 7. [H.3.1] Точечные корректировки перед приёмкой

Отчёт по пунктам ТЗ корректировок — TARGETED_CORRECTIONS_REPORT.md;
спецификации — STATE_AND_LIFECYCLE_SPECIFICATION.md (§1.5, §2, §4) и
EVENT_PROCESSING_SPECIFICATION.md (§1, §2.4, §3). Архитектурные
следствия:

1. Restore-политика оформлена константами lifecycle.py (одна точка
   истины рядом с таблицей переходов) и проверяется экземпляром до
   проверки identity.
2. Усиление integrity_check: сигнатура приняла stateful_instance_ids
   (состав обязательных состояний = Definition + зарегистрированные
   stateful-реализации; фиксируется при resolve исполнителей).
3. Событие — носитель привязки прогона и потока; экземпляр проверяет
   их ДО дедупа и последовательности (порядок проверок зафиксирован
   спецификацией и тестами).
4. Поток событий: reset() и RESET_REQUESTED симметрично увеличивают
   event_stream_epoch; initialize() из RESET поток сохраняет.
5. Ни один файл предыдущих этапов не изменён; ни одна новая внешняя
   зависимость не добавлена.

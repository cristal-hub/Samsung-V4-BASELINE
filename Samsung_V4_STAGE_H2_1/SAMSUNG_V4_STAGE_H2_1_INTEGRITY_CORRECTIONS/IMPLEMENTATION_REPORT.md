# STAGE H.2.1 — IMPLEMENTATION REPORT

Дата: 2026-11-30 (UTC)
База: H.2 (`173a8f81c104e8182b7983903a6c0a91e36908d6`)

---

## 1. Объём работ (по задачам ТЗ H.2.1)

| Задача ТЗ | Статус | Результат |
|---|---|---|
| A. Deep immutability Strategy Definition | ВЫПОЛНЕНО | `strategy_definitions/model.py` + новый `validators/immutability.py` |
| B. Deep immutability Strategy Passport | ВЫПОЛНЕНО | `strategy_passports/builder.py` |
| C. Аудит иммутабельности остальных объектов | ВЫПОЛНЕНО | `DEEP_IMMUTABILITY_AUDIT.md` (таблица §3) |
| D. Тесты H.2.1 (D1–D5) | ВЫПОЛНЕНО | 58 новых тестов, группы D1/D2/D3/D4 (D5 = регрессия) |
| E. Документация и доказательства | ВЫПОЛНЕНО | этот комплект + NO_CHANGES_PROOF + SHA256_MANIFEST |
| F. Проверка совместимости | ВЫПОЛНЕНО | §4 настоящего отчёта |

## 2. Изменённые/новые файлы

Все файлы поставки находятся ТОЛЬКО в
`SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS/`. Автоматическая замена
файлов в существующих каталогах НЕ выполнялась; установка исправлений —
ручной шаг по INTEGRATION_INSTRUCTIONS.md.

### 2.1 Новый файл (additive)

`corrected_modules/validators/immutability.py` — минимальная утилита
глубокой неизменяемости:

* `deep_freeze(value)` — рекурсивная заморозка: `dict/Mapping →
  types.MappingProxyType`, `list → FrozenList`, `tuple → tuple`,
  скаляры без изменений; не-JSON типы и циклы отклоняются
  (ImmutabilityError, fail-closed) ДО заморозки;
* `jsonable_copy(value)` — независимая копия из ОБЫЧНЫХ JSON-структур
  (dict/list) для всех `as_dict()`/identity-payload;
* `FrozenList(tuple)` — неизменяемый JSON-массив, сравнимый со
  списком/кортежем того же содержимого. ПРЕЦЕДЕНТ: Stage A.2.1
  `candidate/strategy_api.py::ImmutableList` (тот же паттерн: tuple-
  подкласс, сравнение по содержимому, tuple-хеш, picklable). Это НЕ
  новый framework — одна утилита + один тип ошибки + один tuple-подкласс.

### 2.2 Исправленные файлы (полные версии с исходными относительными путями)

| Файл | Что изменено (unified diff — см. diffs/) |
|---|---|
| `strategy_definitions/model.py` | `__post_init__`: рекурсивная заморозка `parameters`, `entry_logic`, `exit_logic`, `constraints`, `data_requirements`, `display_metadata` (deep_freeze вместо плоского MappingProxyType(dict(...))); `as_dict()`: jsonable_copy вместо copy.deepcopy(dict(...)) |
| `strategy_passports/builder.py` | `StrategyPassport.__post_init__`: рекурсивная заморозка payload на ЛЮБОМ пути создания (build_passport/from_mapping/конструктор); `as_dict()`: jsonable_copy; constraints/data_requirements паспорта: jsonable_copy |
| `parameter_profiles/model.py` | `__post_init__`: deep_freeze `params` и каждой привязки (включая вложенный `source`); `as_dict()`/`identity_payload()`: jsonable_copy |
| `block_registry/model.py` | `BlockRegistration.__post_init__`: deep_freeze `param_specs` (вложенные значения спецификаций); `as_dict()`: jsonable_copy для param_specs |
| `active_selection/model.py` | `SelectionRecord.__post_init__`: deep_freeze `scope` (раньше поле вообще не защищалось); `as_dict()`: jsonable_copy |

`strategy_passports/verify.py`, `validators/canonical.py`,
`validators/persistence.py` и все остальные модули H.2 НЕ изменялись:
аудит показал, что они не требуют правок (см.
DEEP_IMMUTABILITY_AUDIT.md §4).

## 3. Ключевые семантические решения

1. **JSON-массивы внутри замороженных структур представлены
   FrozenList** (tuple-подкласс с сравнением по содержимому со
   list/tuple). Это сохраняет наблюдаемые равенства
   (`passport.payload["supported_engines"] == []`) — исходные тесты
   H.2 проходят БЕЗ единой правки (требование приёмки №7). Без
   FrozenList (голый tuple) один исходный тест H.2 падал бы
   (`() == []` — False); с FrozenList — PASS.
2. **`as_dict()` обязан возвращать обычные JSON-структуры**
   (ТЗ §4.3): все as_dict/identity_payload переведены на
   jsonable_copy — mappingproxy/tuple/FrozenList не попадают в
   сериализованный документ; проверяется тестом `assert_plain_json`
   (tests/conftest.py) в D1/D2/D3.
3. **Контейнеры всегда пересоздаются** при deep_freeze: изменение
   исходного mapping после загрузки не влияет на объект (D1.1, D2.10,
   D3.3b, D3.7b); разделяются только неизменяемые скаляры.
4. **Fail-closed на не-JSON и циклах**: set/bytes/объекты/NaN/циклы
   отклоняются ImmutabilityError до заморозки (D1.8); direct
   constructor paths тоже защищены (D1.8b).
5. **Сценарий ТЗ §5.3** («вложенное содержимое изменено, объект
   сообщает старый SHA») закрыт на уровне объекта: мутация отклоняется,
   passport_sha256 остаётся согласованным, self-hash проверка проходит
   на НЕПОВРЕЖДЁННОМ объекте (D2.8); подмена целого payload с чужим
   содержимым и старым SHA детектируется verify_passport_sha256_integrity
   (D2.8b).

## 4. Совместимость публичных API (ТЗ §9)

Публичные контракты H.2 сохранены без изменений:

| API | Проверка |
|---|---|
| Definition API (from_mapping, as_dict, material_payload, definition_sha256, block_by_instance, definition_level_param_*, entry_exit_summary) | регрессия H.2 test_a/test_f + D1 |
| Parameter Profile API (from_mapping, as_dict, identity_payload, ProfileStore, save/load_profile) | регрессия test_b/test_j + D3 |
| Block Registry API (register, promote, get, require, entries, block_ids, versions_of, count, catalog_versions, catalog_sha256) | регрессия test_c + D3 |
| Strategy Passport API (build_passport, from_mapping, as_dict, passport_sha256, definition_sha256, verify_passport, verify_passport_sha256_integrity) | регрессия test_d + D2 |
| Active Selection API (ActiveSelectionManager.activate/current_*/history_*, SelectionLog, SelectionLogStore) | регрессия test_e + D3 |
| Stage A Bridge API (param_spec_from_dict(s), validate_params, normalize_params, compute_config_hash, build_strategy_config, stage_a_version_info, assert_public_api_unchanged) | регрессия test_i (15 тестов) |
| canonical serialization (canonical_json/canonical_sha256) | не изменялись; D4 + золотые якоря |
| persistence API (stamp/verify/write_once/load_json) | не изменялись; регрессия test_j |

Смысл полей, схемы документов и правила назначения профилей НЕ
изменены. Изменение внутренней реализации (способ хранения) допустимо
по ТЗ §9 при сохранении публичных контрактов — выполнено.

Stage A публичный API не изменялся (мост продолжает проверять SHA-256
якорь файла candidate/strategy_api.py и сигнатуры функций — тест
группы I проходит).

Stage G.2 Identity Sidecar v1, ResearchRunSpec, Stage E — не
затронуты (в дереве нет ни одного изменения, см. NO_CHANGES_PROOF.txt).

## 5. Параметры тестовой среды (фактические)

* Python 3.12.16 (CPython, Debian trixie) — полный набор: H.2
  регрессия 159 passed + 1 skipped; H.2.1 58 passed.
* Python 3.11.6 (CPython, uv-distribution) — те же результаты.
* pytest: 9.0.2 (3.12) / 9.2.0 (3.11.6).
* Полные протоколы: см. H2_REGRESSION_REPORT.md §3 и
  PYTHON_COMPATIBILITY_REPORT.md §3.

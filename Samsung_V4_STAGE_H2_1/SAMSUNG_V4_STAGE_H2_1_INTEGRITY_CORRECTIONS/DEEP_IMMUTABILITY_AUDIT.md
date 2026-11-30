# STAGE H.2.1 — DEEP IMMUTABILITY AUDIT

Дата: 2026-11-30 (UTC)
База: H.2 (`173a8f81c104e8182b7983903a6c0a91e36908d6`)

Метод: (1) чтение всех модулей, где заявлена иммутабельность;
(2) ЭМПИРИЧЕСКИЕ пробы мутаций на НЕИЗМЕНЁННОМ коде H.2 (21 проба);
(3) исправления; (4) повтор пробы на исправленном коде; (5) тесты
D1–D4 (58 тестов) + полная регрессия H.2 на двух версиях Python.

---

## 1. Итоговая таблица аудита (формат ТЗ §6)

| Класс | Глубокая защита | Независимый as_dict | Результат |
|---|---|---|---|
| DefinitionDocument | БЫЛО: FAIL (плоская защита) → СТАЛО: PASS | БЫЛО: PASS → СТАЛО: PASS (теперь без спец. типов) | **ИСПРАВЛЕН** |
| StrategyPassport | БЫЛО: FAIL (только frozen dataclass) → СТАЛО: PASS | БЫЛО: PASS → СТАЛО: PASS | **ИСПРАВЛЕН** |
| ParameterProfile | БЫЛО: FAIL (bindings[i].source изменяем) → СТАЛО: PASS | БЫЛО: PASS → СТАЛО: PASS | **ИСПРАВЛЕН** |
| BlockRegistration | БЫЛО: FAIL (param_specs[i][...] изменяем) → СТАЛО: PASS | БЫЛО: PASS* → СТАЛО: PASS | **ИСПРАВЛЕН** |
| SelectionRecord | БЫЛО: FAIL (scope вообще не защищён) → СТАЛО: PASS | БЫЛО: PASS → СТАЛО: PASS | **ИСПРАВЛЕН** |
| EngineEndorsement | PASS (все поля — str, frozen dataclass) | PASS | **БЕЗ ИЗМЕНЕНИЙ** (защита была достаточной) |
| BlockInstance | PASS (frozen dataclass, str + str-Enum) | PASS | **БЕЗ ИЗМЕНЕНИЙ** |
| BlockRegistry (контейнер) | PASS (изменяем по РОЛИ — register/promote; записи глубоко защищены через BlockRegistration; entries() возвращает tuple) | — | **БЕЗ ИЗМЕНЕНИЙ** |
| ValidatedProfile | PASS (frozen dataclass, скаляры + profile) | — | **БЕЗ ИЗМЕНЕНИЙ** |
| SelectionLog / SelectionLogStore | PASS (append-only; history() → tuple; записи защищены через SelectionRecord) | — | **БЕЗ ИЗМЕНЕНИЙ** |
| DefinitionStore / ProfileStore | PASS (изменяемые контейнеры по роли; хранят защищённые объекты; дубликаты запрещены) | — | **БЕЗ ИЗМЕНЕНИЙ** |

\* as_dict BlockRegistration возвращал `[dict(spec) for spec in ...]`:
после глубокой заморозки вложенные значения стали бы tuple — это
означало бы попадание внутренних типов в документ; переведён на
jsonable_copy (обычные list).

## 2. Эмпирические пробы ДО исправления (неизменённый H.2, 173a8f81)

Python 3.12.16. Пробы — попытки записи во вложенные структуры.
Результат «MUTATION SUCCEEDED» = объект изменён НА МЕСТЕ без исключения.

| # | Проба | Результат до | Результат после исправления |
|---|---|---|---|
| 1 | `definition.entry_logic["mandatory"][0]["condition_id"] = "hacked"` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 2 | `definition.entry_logic["mandatory"].append({...})` | **MUTATION SUCCEEDED** | blocked (AttributeError) |
| 3 | `definition.entry_logic["scoring_groups"][0]["conditions"][0]["operator"] = "lt"` (definition со scoring-группой) | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 4 | `definition.entry_logic["scoring_groups"][0]["weight_param"] = "hacked"` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 5 | `definition.exit_logic["rules"][0]["priority"] = 999` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 6 | `definition.constraints["long_only"] = False` (внешний уровень) | blocked (MappingProxyType) | blocked |
| 7 | `definition.parameters[0]["description"] = "hacked"` | blocked (внешний уровень) | blocked |
| 8 | `passport.payload["strategy_id"] = "hacked"` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 9 | `passport.payload["blocks"].append({"instance_id": "ghost"})` | **MUTATION SUCCEEDED** | blocked (AttributeError) |
| 10 | `passport.payload["blocks"][0]["status"] = "TESTED"` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 11 | `passport.payload["param_specs"][0]["name"] = "hacked"` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 12 | `passport.payload["supported_engines"].append("x")` | **MUTATION SUCCEEDED** | blocked (AttributeError) |
| 13 | passport_sha256 ПОСЛЕ проб 8–12 | **STALE (старый hash)** | CONSISTENT (объект не изменился) |
| 14 | verify_passport_sha256_integrity ПОСЛЕ проб 8–12 | PassportMismatchError (объект уже повреждён) | PASSED (объект цел) |
| 15 | `profile.params["vol_filter.spike_factor"] = 9.9` | blocked (MappingProxyType) | blocked |
| 16 | `profile.param_spec_bindings[0]["source"]["kind"] = "definition"` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 17 | `record.scope["figi"] = "HACKED"` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 18 | `record.scope.update({"scope_type": "GLOBAL"})` | **MUTATION SUCCEEDED** | blocked (AttributeError) |
| 19 | `entry.param_specs[0]["name"] = "hacked"` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 20 | `entry.param_specs[0]["minimum"] = -1` | **MUTATION SUCCEEDED** | blocked (TypeError) |
| 21 | `entry.engine_ids.append(...)` (tuple-поле) | blocked (tuple) | blocked |

Примечание к пробам 13–14 (сценарий ТЗ §5.3): на неизменённом H.2
паспорт МОЖНО было испортить на месте; свойство `passport_sha256`
при этом продолжало сообщать СТАРЫЙ hash (объект «лгал» о своей
идентичности). Полная проверка self-hash после этого падала
(PassportMismatchError) — т.е. «ошибочного прохода» проверки на
повреждённом объекте не происходит, НО повреждённый объект уже
существовал и его свойство было неконсистентно. После исправления
повреждение невозможно в принципе (пробы 8–12 отклоняются), и
свойство/проверка всегда согласованы (D2.8, D2.8b).

## 3. Что именно было исправлено

### 3.1 Task A — DefinitionDocument (`strategy_definitions/model.py`)

Было (H.2): `types.MappingProxyType(dict(value))` — защищён ТОЛЬКО
внешний словарь каждого поля; вложенные dict/list изменяемы
(пробы 1–5).

Стало: `__post_init__` вызывает `deep_freeze` для `parameters`,
`entry_logic`, `exit_logic`, `constraints`, `data_requirements`,
`display_metadata` — рекурсивно на каждом уровне. `as_dict()`
возвращает `jsonable_copy` (независимые обычные dict/list; спец.
типы в документ не попадают; изменение копии не влияет на объект).
`definition_sha256()` не изменился: канонический JSON идентичен
(золотой якорь D4.2).

### 3.2 Task B — StrategyPassport (`strategy_passports/builder.py`)

Было (H.2): `@dataclass(frozen=True)` + `payload` как plain dict —
защищено только ПРИСВАИВАНИЕ атрибута; вложенные структуры изменяемы
(пробы 8–12); stale-SHA сценарий воспроизводим (пробы 13–14).

Стало: `__post_init__` рекурсивно замораживает payload на ЛЮБОМ пути
создания (`build_passport`, `from_mapping`, прямой конструктор).
Запись в любой уровень невозможна → `passport_sha256` не может
разойтись с содержимым объекта. `as_dict()` — jsonable_copy.
`verify_passport()` / `verify_passport_sha256_integrity()` НЕ
изменялись (работают на as_dict-копиях). `passport_sha256` не
изменился (золотой якорь D4.3).

### 3.3 Task C — остальные объекты

* ParameterProfile: `params` защищался только снаружи; вложенность
  `param_spec_bindings[i]["source"]` была изменяема (проба 16) →
  deep_freeze обеих структур; as_dict/identity_payload → jsonable_copy.
* BlockRegistration: `param_specs` — кортеж плоских копий dict,
  вложенные значения изменяемы и разделялись с источником (пробы
  19–20) → deep_freeze в `__post_init__`; as_dict → jsonable_copy.
* SelectionRecord: `scope` вообще не защищался (пробы 17–18) →
  deep_freeze в `__post_init__`; as_dict → jsonable_copy.
* EngineEndorsement, BlockInstance: все поля — str/bool/int/str-Enum
  в frozen dataclass — глубоко неизменяемы БЕЗ правок.
* BlockRegistry/SelectionLog/Stores: контейнеры по РОЛИ изменяемы
  (register/promote/append — это их контракт), хранимые записи
  глубоко защищены; `entries()`/`history()` возвращают tuple;
  дубликаты запрещены. Правок не требуется.
* validators/canonical.py, validators/persistence.py: чистые функции,
  изменяемое состояние отсутствует; hash вычисляется только на чтение.
  Правок не требуется.

## 4. Обходы иммутабельности, проверенные тестами

Прямой обход «через вложенный список/словарь/их комбинацию» (ТЗ
§4.2.3) закрыт: каждый уровень — proxy (запись → TypeError) или
FrozenList/tuple (append/insert/remove/pop/+= → AttributeError/
TypeError). Тесты, доказывающие отсутствие обхода:

* D1.2, D1.2b, D1.3 — вложенный dict/list Definition;
* D1.4, D1.4b, D1.4c, D1.4d — вложенность 3–5 уровней (scoring_groups,
  exit_logic, display_metadata, parameters);
* D1.1 — изменение исходного mapping после загрузки (все контейнеры);
* D1.5, D1.5b — независимость и «обычность» as_dict;
* D1.8, D1.8b, D1.8c — отказ не-JSON/циклов (fail-closed);
* D2.1–D2.3b — payload верхнего уровня, вложенный dict, вложенный
  список, param_specs/logic_components/entry_exit_summary/constraints;
* D2.4, D2.4b — независимость as_dict паспорта;
* D2.8/D2.8b — stale-SHA сценарий ТЗ §5.3 (закрыт/детектируется);
* D2.9, D2.10 — внешние копии не влияют на оригинал;
* D3.1–D3.8 — Profile/Registration/Selection/Endorsement/Registry.

## 5. Детерминизм после исправлений

Все пять хешей ПОБИТОВО равны значениям, вычисленным на неизменённом
H.2 (173a8f81), для канонических fixture-данных (tests/h21_golden.py):

| Хеш | Золотое значение (= якорь H.2) | Тест |
|---|---|---|
| definition_sha256 | `a826eba6fd8330b5ab080b0efed6587e876be48d0ae767807be84528a19df59b` | D1.7, D4.2 |
| passport_sha256 | `dcffb4b63ab7ff543e1bab34d5c15c9039a26812cb93bcebccbbc16db9465357` | D2.4, D4.3 |
| profile_hash | `8e1f53efb814b37b416b89c131fa23eb55af49fdcfb2ed87307f11b235f83afc` | D4.4 |
| config_hash | `e1eb7f6a3415352c7ab195f94953580fd41c0d5fddaf09680e2873c7bafbb606` | D4.5 |
| catalog_sha256 | `39bc800aed4013db39517ca56e04cdd2cd204963c762b5d5233f9065308a6fdc` | D4.6 |

## 6. Unified diff каждого исправления

Файлы в `diffs/` (полные исправленные файлы — в corrected_modules/):

* diff_strategy_definitions_model.py.diff (115 строк)
* diff_strategy_passports_builder.py.diff (79 строк)
* diff_parameter_profiles_model.py.diff (99 строк)
* diff_block_registry_model.py.diff (72 строки)
* diff_active_selection_model.py.diff (60 строк)

Всё остальное в исправленных файлах побитово совпадает с H.2.

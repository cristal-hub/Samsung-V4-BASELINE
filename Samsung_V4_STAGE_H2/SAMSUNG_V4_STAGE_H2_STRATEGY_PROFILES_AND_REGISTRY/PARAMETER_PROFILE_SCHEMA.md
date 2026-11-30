# SAMSUNG V4 — STAGE H.2 — PARAMETER PROFILE SCHEMA

Спецификация профиля параметров `parameter_profile_v1`. Реализация:
`parameter_profiles/model.py`, `parameter_profiles/validate.py`,
`parameter_profiles/store.py`; информативная JSON Schema —
`schemas/parameter_profile_v1.schema.json`.

## 1. Главный принцип

**Один Strategy Definition → несколько независимых Parameter Profiles**
(ТЗ §5). Профиль хранит ЗНАЧЕНИЯ параметров и привязан к КОНКРЕТНОЙ
версии стратегии. Профили не изменяют definition; изменение любого
значимого параметра создаёт ДРУГУЮ идентичность конфигурации
(config_hash Stage A). Пример поставки: три профиля
`conservative_demo` / `balanced_demo` / `aggressive_demo` одной
definition `user_trend_example:1.0.0` → три разных config_hash
(значения — произвольные архитектурные примеры, НЕ согласованные
торговые настройки; ТЗ §5 «Это только примеры имён профилей»).

## 2. Состав документа (ровно эти ключи; неизвестные — ошибка)

| Ключ | Обяз. | Тип/правила |
|---|---|---|
| `schema_version` | да | ровно `"parameter_profile_v1"` |
| `profile_id` | да | snake_case `^[a-z][a-z0-9_]{2,63}$`; уникален внутри strategy_id |
| `profile_version` | да | строгий SemVer (монотонная история версий одного profile_id) |
| `strategy_id` | да | должен совпадать с definition |
| `strategy_version` | да | обязан совпадать с definition ТОЧНО (без «совместимости по префиксу») |
| `param_spec_bindings` | да | список явных ссылок на ParamSpec-источники (§3) |
| `params` | да | отображение `{union_name: value}`; непустое; JSON-значения |
| `created_at_utc` | да | ISO-8601 UTC (`...Z`), парсится; **МЕТАДАННЫЕ** |
| `notes` | нет | строка ≤1024; **МЕТАДАННЫЕ** |

## 3. Привязки ParamSpec (ссылки на источники описаний)

```json
{"param_name": "trend_filter.adx_period",
 "source": {"kind": "block_instance", "instance_id": "trend_filter"}},
{"param_name": "entry_histogram_min",
 "source": {"kind": "definition"}}
```

* `kind=block_instance` — имя обязано быть вида
  `<instance_id>.<param>` и `source.instance_id` обязан совпадать с
  префиксом имени;
* `kind=definition` — имя без точки; `instance_id` запрещён;
* привязки покрывают `params` 1:1 В ОБЕ стороны: значение без привязки
  — ошибка; привязка без значения — ошибка; дубликат привязки — ошибка.
  Так выполняется требование ТЗ §5 «ссылки на соответствующие
  ParamSpec» без дублирования доменов (домены — Stage A).

## 4. Валидация (все правила fail-closed, порядок фиксирован)

1. Привязка к версии: `strategy_id` + `strategy_version` профиля
   обязаны совпасть с definition; профиль от другой версии НЕ
   применяется автоматически (ТЗ §5 правило 5).
2. Union-набор параметров собирается против definition + реестра
   (попутно проверяются все ссылки на блоки).
3. Привязки: цели существуют; покрытие 1:1 (обе стороны).
4. Значения валидируются ТОЛЬКО публичным API Stage A
   (`validate_params_against_specs`): отсутствующий обязательный
   параметр — ошибка; неизвестный параметр — ошибка; неверный
   тип/диапазон/bool-подмена — ошибка; NaN/Infinity — ошибка.
5. Нормализация Stage A (`normalize_params_by_specs`) → канонические
   типы; необязательные параметры получают ЯВНЫЙ default из ParamSpec
   (документированный в описании блока/definition; скрытых подстановок
   нет — Stage A подставляет только объявленные default).
6. `config_hash = strategy_api.compute_config_hash(strategy_id,
   strategy_version, normalized)` — РОВНО Stage A.

Результат: `ValidatedProfile{profile, profile_hash, config_hash,
normalized_params}` — иммутабельный.

## 5. Identity профиля

* `profile_hash` = SHA-256 canonical JSON
  `{schema_version, profile_id, profile_version, strategy_id,
  strategy_version, param_spec_bindings, params}`.
  **НЕ входят**: `created_at_utc`, `notes` (метаданные; тест:
  разные даты → одинаковый profile_hash), `content_sha256` (штамп
  целостности ФАЙЛА, см. §7).
* `config_hash` — идентичность ЭФФЕКТИВНОЙ конфигурации; входит в
  identity прогона (G.2-совместимо).
* Различие `profile_hash` и `config_hash`: первый идентифицирует
  ДОКУМЕНТ (авторские формы значений, привязки), второй —
  НОРМАЛИЗОВАННУЮ конфигурацию. Пример: `10` и `10.0` для float-параметра
  дают одинаковый config_hash и разные profile_hash (свойство
  Stage A-нормализации, задокументировано и покрыто тестами).

## 6. Хранилище и независимость

* `ProfileStore` — явное хранилище по ключу
  `(strategy_id, profile_id, profile_version)`; дубликат ключа —
  ошибка (изменение профиля = НОВЫЙ profile_version, тихая перезапись
  запрещена); ограничения на ЧИСЛО профилей нет (ТЗ §14).
* Профили глубоко иммутабельны (`params` — MappingProxyType, привязки —
  кортеж неизменяемых представлений); изменение исходного mapping после
  `from_mapping` не влияет на профиль; изменение одного профиля не
  меняет остальные (группа F тестов).
* `versions_of(strategy_id, profile_id)` — история версий.

## 7. Файловая целостность (прецедент H.1 switching design §1)

`save_profile()` пишет canonical JSON с `content_sha256` (SHA-256
документа БЕЗ штампа), write-once (перезапись запрещена, атомарная
запись — прецедент sidecar G.2). `load_profile_file()` проверяет штамп:
расхождение (повреждение/правка задним числом) — PersistenceError;
никакой «починки на лету».

## 8. Пример (из поставки, сокращён)

```json
{
  "schema_version": "parameter_profile_v1",
  "profile_id": "conservative_demo",
  "profile_version": "1.0.0",
  "strategy_id": "user_trend_example",
  "strategy_version": "1.0.0",
  "param_spec_bindings": [
    {"param_name": "trend_filter.adx_period",
     "source": {"kind": "block_instance", "instance_id": "trend_filter"}},
    {"param_name": "entry_histogram_min", "source": {"kind": "definition"}}
  ],
  "params": {
    "trend_filter.adx_period": 14,
    "trend_filter.trend_threshold": 25.0,
    "entry_histogram_min": 0.0
  },
  "created_at_utc": "2026-11-30T00:00:00Z",
  "notes": "Архитектурный пример множественного профиля: значения ... "
           "НЕ являются согласованной торговой настройкой (ТЗ H.2 §5)."
}
```

Фактические identity-значения примера поставки (см. examples/):

| profile_id | profile_hash | config_hash |
|---|---|---|
| conservative_demo | `8e1f53efb814b37b416b89c131fa23eb55af49fdcfb2ed87307f11b235f83afc` | `e1eb7f6a3415352c7ab195f94953580fd41c0d5fddaf09680e2873c7bafbb606` |
| balanced_demo | `2546cbe19cfe153d539ddc9a812fe8674b88ee91e4e5e149c98b1466da2ba050` | `dea469c866118cb4c0ce9f5950c3f21d5efe1b5e362de0e0d720096367b3cd7b` |
| aggressive_demo | `5cf6f9748b6affd4296b28e1faa3ccc7fcb576d6357acd98e15349c8e0d2745f` | `65c69cb6a28a32144f397426ba22c2207b0f01f29485eeb45137e0290cb14017` |

## 9. Что сознательно НЕ входит в профиль

Ключи движка/риска/исполнения (`commission_rate`, `stop_loss_fraction`,
`take_profit_fraction`, …), `PROFILE`, `USE_SANDBOX`, `ACTIVE_STRATEGY`,
секреты, механизмы принудительных сделок — физически невозможны:
union-набор параметров определяется ParamSpec-ми definition/блоков, а
неизвестные ключи отклоняются (тест `test_no_h2_changes_to_engine_config_keys`
проверяет и отсутствие в union-наборе, и отказ при подстановке;
прецедент USER_STRATEGY_SWITCHING_DESIGN.md §2 H.1).

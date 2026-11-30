# SAMSUNG V4 — STAGE H.2 — STRATEGY DEFINITION SCHEMA

Спецификация машиночитаемого определения пользовательской стратегии
`strategy_definition_v1`. Реализация: `strategy_definitions/model.py`
(строгая сборка), `strategy_definitions/validate.py` (ссылки против
реестра), `schemas/strategy_definition_v1.schema.json` (информативная
JSON Schema). Авторитетная валидация — Python, fail-closed.

## 1. Назначение и границы

Definition описывает СТРУКТУРУ стратегии: блоки, их роли, связи,
логику входа/выхода, ограничения, требования к данным. ТЗ §4:
«В Definition не должны храниться пользовательские значения параметров».
Значения живут ТОЛЬКО в профилях (parameter_profiles/). Definition
иммутабельно; изменение логики меняет `definition_sha256`; профиль от
другой версии definition не применяется автоматически.

## 2. Состав документа (ровно эти ключи; неизвестные — ошибка)

| Ключ | Обяз. | Тип/правила |
|---|---|---|
| `schema_version` | да | ровно `"strategy_definition_v1"` |
| `strategy_id` | да | snake_case `^[a-z][a-z0-9_]{2,63}$` |
| `strategy_version` | да | строгий SemVer `MAJOR.MINOR.PATCH` |
| `family` | да | snake_case; реестр семейств РАСШИРЯЕМ — фиксированный перечень семейств СТРАТЕГИЙ архитектурой не задаётся (ТЗ §14); fixture-пример: `trend_following` |
| `name` | да | строка 1..128 |
| `description` | да | строка 1..512 |
| `blocks` | да | список 1..64 экземпляров (см. §3) |
| `parameters` | нет | список 0..64 объявлений ParamSpec УРОВНЯ definition (§4) |
| `entry_logic` | нет | `{mandatory?, scoring_groups?, veto?}` (§5) |
| `exit_logic` | нет | `{rules: [...]}` (§6) |
| `constraints` | нет | `{long_only?, requires_calendar?}` — только bool; пустой объект запрещён |
| `data_requirements` | нет | `{min_history_candles?: int>=1}`; пустой запрещён |
| `display_metadata` | нет | метаданные отображения ТЗ §9 (см. PARAMETER_DISPLAY_METADATA.md) |

Ограничения схемы (решения H.2, зафиксированы и тестами): `MAX_BLOCKS=64`,
`MAX_DEFINITION_PARAMETERS=64`, `MAX_LOGIC_DEPTH=4` (вложенность групп),
`MAX_GROUP_WIDTH=16`, `MAX_SCORING_GROUPS=8`, `MAX_LOGIC_ITEMS=32`.

## 3. Блоки: экземпляры и роли

```json
{"instance_id": "trend_filter", "block_id": "adx_regime",
 "block_version": "1.0.0", "role": "entry_filter"}
```

* `instance_id` — уникален в definition (дубликат — ошибка);
* `(block_id, block_version)` — обязан существовать в BlockRegistry
  (проверка `validate_references`; незарегистрированный блок/версия —
  отказ, ТЗ §4);
* `role` — закрытый словарь: `entry_filter`, `entry_confirmation`,
  `exit_rule`, `risk_declaration`.

Согласование роли и семейства (проверяется против реестра):
* `exit_rule` — блок семейства `position_management_exit`;
* `risk_declaration` — блок семейства `risk_declaration`;
* условия entry_logic ссылаются только на экземпляры ролей
  `entry_filter`/`entry_confirmation`; `risk_declaration`-экземпляры в
  логике не участвуют (это ДЕКЛАРАЦИИ, не вычислимые условия).

## 4. Параметры: два источника и union-имена

1. **Параметры экземпляров блоков** — приходят из ParamSpec записи
   реестра. Union-имя: `<instance_id>.<param_name>` — два экземпляра
   одного блока не конфликтуют; структура стратегии законно входит в
   identity (переименование экземпляра меняет config_hash).
2. **Параметры уровня definition** — явные объявления в `parameters`
   (имена БЕЗ точек). Это ParamSpec-описания (name, param_type,
   description, required, default, minimum, maximum,
   exclusive_maximum), проверяемые мостом Stage A; значений здесь нет.

Union-набор = объединение обоих источников; конфликты имён — ошибка.
Пример fixture: `trend_filter.adx_period`, `momentum.fast_period`,
`entry_histogram_min` (уровень definition).

## 5. Entry Logic

```json
{
  "mandatory": [<condition|group>, ...],        // >= 1 элемент, все истинны
  "scoring_groups": [ {"group_id", "conditions": [<condition>...],
                       "weight_param"} ],        // плоские списки, вес — параметр
  "veto": [<condition|group>, ...]              // любой истинный запрещает вход
}
```

* **Условие**: `{condition_id, instance_id, operator, operand_param?}`.
  Закрытый словарь операторов: `is_true, is_false, eq, ne, gt, ge, lt,
  le, crosses_above, crosses_below` (исполнение — H.3/H.5; добавление
  оператора = изменение схемы).
  * операторы `eq/ne/gt/ge/lt/le/crosses_*` ОБЯЗАТЕЛЬНО требуют
    `operand_param` — имени объявленного параметра; литеральные
    значения в definition запрещены (значения — в профилях);
  * `operand_param` ссылается либо на параметр УРОВНЯ definition, либо
    на параметр ТОГО ЖЕ экземпляра (`<instance_id>.<param>`);
    межэкземплярные ссылки H.2 отвергает (задача Decision Engine, H.5);
  * `is_true/is_false` — без operand_param (наличие — ошибка).
* **Группа**: `{group_id, type: "and"|"or", children: [<cond|group>, ...]}`
  — минимум 2 ребёнка, максимум 16, глубина вложения ≤ 4.
* **Scoring-группа**: плоский список условий (без вложенных групп,
  1..16), `weight_param` — ТОЛЬКО параметр уровня definition, тип
  `float`, `minimum >= 0` (веса отрицательными не бывают).
* Пустой `entry_logic` {} — ошибка (пустые конструкции не «игнорируются
  молча», ТЗ §4).

## 6. Exit Logic

```json
{"rules": [{"rule_id": "...", "instance_id": "...", "priority": 10}]}
```

1..32 правил; `instance_id` — экземпляр роли `exit_rule`; один экземпляр
— одно правило; `rule_id` уникален; `priority` — целое 0..1000
(порядок применения правил; исполнение — Exit Engine, H.10).

## 7. Идентичность definition

`definition_sha256` = SHA-256 canonical JSON **материальной** части
документа — весь документ БЕЗ ключа `display_metadata`
(`validators/materiality.py` — единый источник правила).

* изменение ЛЮБОГО материального поля (блоки, версии, логика, операторы,
  объявления параметров, constraints, data_requirements, name,
  description, family) → ДРУГОЙ hash (тест фиксирует 5 вариантов);
* изменение `display_metadata` → hash НЕ меняется (граница
  материальности; тест в обе стороны);
* повторные вычисления побитово совпадают; JSON round-trip сохраняет
  hash.

## 8. Валидационные слои (все fail-closed)

| Слой | Что проверяет | Без реестра? |
|---|---|---|
| `from_mapping` | неизвестные ключи, обязательные поля, типы, ID/SemVer, роли, операторы, структуры логики, ограничения глубины/ширины, JSON-безопасность значений | да |
| `validate_references` | существование (block_id, block_version), согласование ролей и семейств, разрешимость operand_param/weight_param/display_metadata, развёртывание union-набора в ParamSpec Stage A | нет |

Частично валидный документ не существует: `DefinitionDocument` не
создаётся при любой ошибке (никаких «частично загруженных» объектов).
Внутренние поля глубоко заморожены (MappingProxyType); `as_dict()`
отдаёт глубокую копию — внешние мутации невозможны (группа F тестов).

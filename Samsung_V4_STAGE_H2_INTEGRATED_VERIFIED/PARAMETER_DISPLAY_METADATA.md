# SAMSUNG V4 — STAGE H.2 — PARAMETER DISPLAY METADATA

Метаданные отображения параметров (ТЗ §9). Реализация:
`strategy_definitions/model.py::_validate_display_metadata`,
`validators/materiality.py` (граница материальности), раздел
`display_metadata` в definition; полное описание полей — в
STRATEGY_DEFINITION_SCHEMA.md §2 и `schemas/strategy_definition_v1.schema.json`.

## 1. Назначение

Архитектура готовит ДВА способа отображения параметров в будущем
интерфейсе:

* **Simple Mode** — ориентировочно 10–15 наиболее важных настроек
  выбранной стратегии;
* **Advanced Mode** — ориентировочно 20–40 релевантных настроек.

Это НЕ фиксированные количества (ТЗ §9): внутренний каталог может
расширяться до 60–100+ блоков и параметров, но пользователь видит
только параметры, реально используемые выбранной стратегией. H.2
реализует ТОЛЬКО метаданные отображения; графический интерфейс НЕ
создаётся (запрещено ТЗ §3).

## 2. Формат

Раздел `display_metadata` definition-документа: отображение
`{union_param_name: {8 полей}}`. Полный набор полей ОБЯЗАТЕЛЕН для
каждого параметра (половинчатые метаданные не «тихо принимаются»):

| Поле | Тип | Смысл |
|---|---|---|
| `display_name` | str 1..128 | человекочитаемое имя |
| `description` | str 1..512 | краткое описание для интерфейса |
| `category` | str 1..64 | группа настроек (например `entry_confirmation`, `trend_filter`, `momentum`) |
| `simple_visible` | bool | показывать в Simple Mode |
| `advanced_visible` | bool | показывать в Advanced Mode |
| `display_order` | int 0..10000 | порядок сортировки |
| `unit` | str ≤32 | единица измерения (`свечей`, `0..100`, `безразмерная`, …) |
| `help_text` | str ≤1024 | развёрнутая подсказка |

Правила:
* ключи — только РЕАЛЬНО объявленные параметры стратегии
  (union-имена: `<instance>.<param>` либо параметр уровня definition);
  ссылка на необъявленный параметр — ошибка `validate_references`;
* неизвестные поля внутри метаданных — ошибка (fail-closed);
* пустой раздел `display_metadata` {} — ошибка.

Пример (из поставки):

```json
"display_metadata": {
  "entry_histogram_min": {
    "display_name": "Минимум гистограммы MACD",
    "description": "Порог подтверждения импульса для входа",
    "category": "entry_confirmation",
    "simple_visible": true,
    "advanced_visible": true,
    "display_order": 10,
    "unit": "безразмерная",
    "help_text": "Значение хранится в профиле параметров, не в definition"
  },
  "trend_filter.trend_threshold": { "...": "..." },
  "momentum.fast_period": { "...": "..." }
}
```

## 3. Граница материальности (важное архитектурное решение)

Метаданные отображения НЕ меняют логику стратегии, поэтому
`display_metadata` ИСКЛУЧЁН из `definition_sha256`
(`validators/materiality.py` — единый источник правила). Всё остальное
содержимое definition — материальное.

Свойство зафиксировано тестами в ОБЕ стороны:
* `test_display_metadata_change_keeps_definition_hash` — изменение
  display_metadata → definition_sha256 НЕ меняется (профили и паспорта
  не инвалидируются косметикой интерфейса);
* `test_material_change_breaks_definition_hash` — изменение любого
  материального поля (логика, версия блока, объявление параметра,
  name/description/family, constraints) → hash меняется.

Это НЕ «тихое игнорирование»: метаданные валидируются структурно
(§2), просто не входят в идентичность ЛОГИКИ. Информативная JSON Schema
помечает раздел соответствующим описанием.

## 4. Связь с паспортами и профилями

* Профили НЕ зависят от display_metadata (у них собственный
  profile_hash; метаданные в профиле отсутствуют).
* Паспорт строится из материальной части; display_metadata не попадает
  в паспорт (ТЗ §7 список полей паспорта его не содержит).
* Будущий UI (после H.3+, отдельное согласование) сможет показывать
  Simple/Advanced списки напрямую из definition текущей стратегии:
  фильтр по `simple_visible`/`advanced_visible`, сортировка по
  `display_order`, группировка по `category`.

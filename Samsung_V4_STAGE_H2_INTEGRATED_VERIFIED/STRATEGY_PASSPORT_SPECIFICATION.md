# SAMSUNG V4 — STAGE H.2 — STRATEGY PASSPORT SPECIFICATION

Спецификация машинно-читаемого Strategy Passport `strategy_passport_v1`.
Реализация: `strategy_passports/builder.py` (детерминированная сборка),
`strategy_passports/verify.py` (fail-closed сверка). Пример поставки:
`examples/user_trend_example.passport.json`.

## 1. Назначение

Паспорт — ПОЛНАЯ идентичность стратегии (ТЗ §7) и единственный источник
`definition_sha256` для будущей Research Identity v2 (прецедент
RESEARCH_IDENTITY_AND_REPRODUCIBILITY.md §5 H.1.1). Изменение Definition,
версии блока или материальной части контракта отражается в паспорте;
«логика изменилась, а паспорт выдаёт прежний hash» невозможно по
построению (паспорт пересобирается из definition+реестра, а не хранится
как независимый файл).

## 2. Состав (ровно эти поля; неизвестные — ошибка)

| Поле | Источник | Комментарий |
|---|---|---|
| `schema_version` | — | ровно `strategy_passport_v1` |
| `strategy_id`, `strategy_version`, `family` | definition | идентификация |
| `definition_sha256` | definition | hash МАТЕРИАЛЬНОЙ части definition |
| `block_catalog_version` | реестр | отсортированный перечень версий каталогов, из которых собран реестр |
| `block_catalog_sha256` | реестр | отпечаток содержимого реестра (change of any block/version/contract → другой hash) |
| `blocks` | definition + реестр | `[{instance_id, block_id, block_version, role, family, status, stateful}]` по instance_id — версии блоков, их РЕАЛЬНЫЙ статус (в поставке — SPECIFIED) и объявление состояния |
| `param_specs` | union-набор | полный набор ParamSpec стратегии (имена экземпляров `<instance>.<param>`, объявления уровня definition), отсортированный по имени |
| `required_params` / `optional_params` | union-набор | списки обязательных/опциональных параметров (required из ParamSpec) |
| `compatible_profiles` | — | `{schema_version: parameter_profile_v1, strategy_id, strategy_version, binding_rule}` — правило совместимости профилей (ТЗ §7 «допустимые профили»: профиль обязан быть привязан к этим id+версии; число профилей не ограничено) |
| `activation_mode` | — | ровно `REGRESSION_ONLY` (Stage A fail-closed; торговая активация в H.2 невозможна) |
| `constraints` | definition | long_only/requires_calendar |
| `data_requirements` | definition | min_history_candles |
| `entry_exit_summary` | definition | `{mandatory_items, veto_items, scoring_groups, exit_rules}` — «ограничения Entry/Exit» |
| `logic_components` | definition + реестр | описание логических компонентов: `{instance_id, block_id, role, purpose, required_history_hint}` — объяснимость состава |
| `supported_engines` | пересечение endorsements всех блоков | в поставке H.2 всегда `[]` |
| `engine_support_status` | — | `NOT_PROVEN` (поставка H.2) либо `PROVEN_FOR_LISTED_ENGINES` |
| `passport_sha256` | — | SHA-256 canonical JSON паспорта БЕЗ этого поля |

## 3. Детерминизм

* одинаковые (definition, реестр) → побитово одинаковый паспорт и
  одинаковый `passport_sha256` (тест: двойная сборка);
* изменение логики definition → другой `definition_sha256` → другой
  паспорт (тест);
* новая версия блока → другой `blocks`/`block_catalog_sha256` → другой
  паспорт (тест);
* добавление записи в реестр → другой `block_catalog_sha256` → другой
  паспорт (тест);
* сортировки везде детерминированы (blocks по instance_id, param_specs
  по имени, engines/version списка отсортированы).

## 4. Сверка паспорта с Definition (обязательна, fail-closed)

`verify_passport(passport, definition, registry)`:
1. паспорт пересобирается заново из definition + реестра;
2. сравнение ПОБИТОВОЕ (canonical JSON) с проверяемым паспортом;
3. любое расхождение → `PassportMismatchError` с перечнем различающихся
   полей («Несовпадение → fail-closed», ТЗ §7); никакой «частичной
   совместимости» не существует;
4. `verify_passport_sha256_integrity(passport)` — независимая проверка
   self-hash без реестра (обнаруживает подмену содержимого паспорта).

`StrategyPassport.from_mapping` дополнительно отклоняет неизвестные
ключи и документы без полного состава полей.

## 5. Совместимость

* Поле `param_specs` паспорта — dict-форма Stage A-совместимых ParamSpec;
  `activation_mode` — значение enum Stage A; `config_hash`-совместимые
  профили связываются правилом `compatible_profiles`.
* H.4 может построить identity core v2 из паспорта без повторного
  чтения definition (паспорт самодостаточен для идентичности стратегии,
  ТЗ §7/§10; целостность обеспечена passport_sha256 + verify).

## 6. Пример поставки (ключевые значения)

```
strategy_id            user_trend_example
strategy_version       1.0.0
family                 trend_following
definition_sha256      8c6a4528eeb4c28a39217b31aaaa19de8caca5c8f6f79e2ce19604a39a24c420
block_catalog_sha256   39bc800aed4013db39517ca56e04cdd2cd204963c762b5d5233f9065308a6fdc
passport_sha256        b7cf8587a255e7d8ccf2d9cf499a8de5d303a829645093ad880590e752798d93
supported_engines      []
engine_support_status  NOT_PROVEN
activation_mode        REGRESSION_ONLY
```

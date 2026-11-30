# SAMSUNG V4 — STAGE H.2 — IMPLEMENTATION REPORT

Отчёт реализации. Соответствие кода и документации проверено: 160
автотестов (группы A–J) выполняются против РЕАЛЬНОГО кода поставки;
примеры поставки валидны теми же механизмами (группа J).

## 1. Что реально реализовано

| Компонент ТЗ | Реализация | Публичный API слоя |
|---|---|---|
| §4 Definition | `strategy_definitions/` (model 600+ строк: строгая сборка; validate: ссылки против реестра; store) | `DefinitionDocument.from_mapping/as_dict/definition_sha256`, `validate_references`, `collect_param_universe`, `collect_required_params`, `stage_a_specs`, `DefinitionStore`, `save/load_definition_file` |
| §5 Parameter Profile | `parameter_profiles/` | `ParameterProfile.from_mapping/as_dict/identity_payload`, `validate_profile→ValidatedProfile{profile_hash, config_hash, normalized_params}`, `profile_hash_of`, `ProfileStore`, `save/load_profile_file` |
| §6 Block Registry | `block_registry/` + начальный каталог 31 блок | `BlockRegistry.register/promote/get/require/entries/catalog_sha256/versions_of`, `BlockRegistration.from_mapping/as_dict`, `EngineEndorsement`, `BlockFamily/BlockStatus`, `load_catalog_document/into_registry`, `register_initial_catalog`, `initial_catalog_sha256` |
| §7 Strategy Passport | `strategy_passports/` | `build_passport`, `StrategyPassport.from_mapping/as_dict`, `verify_passport`, `verify_passport_sha256_integrity` |
| §8 Active Selection (MANUAL) | `active_selection/` | `ActiveSelectionManager.activate/current_for_instrument/current_global/history/history_for_instrument`, `SelectionRecord.from_mapping/as_dict`, `SelectionLog.append/history`, `SelectionLogStore.save/load_all`, `NoActiveSelectionError` |
| §9 Display Metadata | `strategy_definitions/model.py::_validate_display_metadata` + `validators/materiality.py` | 8 полей; исключены из definition_sha256 |
| Схемы | `schemas/*.schema.json` (5 файлов, draft-07, информативные) | — |
| Примеры | `examples/` (definition, 3 профиля, паспорт, 2 selection-записи; все с content_sha256) | — |
| Общий слой | `validators/` (errors, canonical, ids, require, materiality, persistence) | канонизация Stage E/G.2-конвенции, ID-правила, fail-closed примитивы, write-once файлы |
| Мост Stage A | `compat/stage_a_bridge.py` | SHA-якорь `94330280…`, locate/get/reset, `param_spec_from_dict/to_dict(s)`, `validate_params/normalize_params/compute_config_hash/build_strategy_config`, `assert_public_api_unchanged`, `bridge_status` |

Объём: 28 исходных файлов Python (~3 900 строк) + каталог-данные JSON
(31 блок) + 5 JSON Schema + 6 файлов примеров + 11 файлов тестов
(~2 700 строк). Полный SHA256-манифест — SHA256_MANIFEST.txt.

## 2. Ключевые архитектурные решения (и почему)

1. **Валидация значений — только Stage A** (ТЗ §5): мост с SHA-якорем
   принятого strategy_api.py; вторая система описания параметров не
   создана; fallback-валидатора нет (fail-closed при отсутствии файла).
2. **Union-имена параметров `<instance_id>.<param>`** — два экземпляра
   одного блока не конфликтуют; структура стратегии законно входит в
   config_hash (переименование экземпляра = другая конфигурация).
3. **Литеральные пороги запрещены в definition** — только
   `operand_param`/`weight_param` на объявленные параметры; значения
   физически есть только в профилях.
4. **Граница материальности** — display_metadata исключён из
   definition_sha256 (единый источник правила: validators/materiality);
   тесты в обе стороны.
5. **Монотонный promote блоков** — статус повышается только вверх,
   материальный контракт побитово неизменен; легитимно меняются только
   status/implementation_ref/engine-совместимость (последняя — при
   полном покрытии endorsements).
6. **Пересечение endorsements для паспорта** — supported_engines =
   пересечение по ВСЕМ блокам; в поставке всегда `[]`/NOT_PROVEN —
   честное отражение состояния.
7. **Selection-запись пересчитывает config_hash в момент активации** —
   валидация «на доверии» к моменту сохранения не допускается.
8. **Глубокая иммутабельность** — MappingProxyType на внутренних dict
   (прецедент ImmutableMapping Stage A.1, но собственный лёгкий механизм,
   не копирование принятого кода).

## 3. Какие публичные API Stage A использованы

ParamSpec, ParamType, StrategyConfig, StrategyConfigError,
validate_params_against_specs, normalize_params_by_specs,
compute_config_hash, validate_config_hash_format, константы
CONFIG_HASH_*. Полное описание — STAGE_A_PUBLIC_API_COMPATIBILITY.md.
`Strategy`/`evaluate_entry` не используются (H.3).

## 4. Что описано, но сознательно НЕ реализовано (статусы)

| Элемент | Статус | Причина |
|---|---|---|
| Исполнение блоков (Block/BlockContext/BlockResult) | ОПИСАН контрактом записи реестра | H.3/H.5 (Runtime и Decision Engine); ТЗ §6 запрещает преждевременную реализацию |
| IMPLEMENTED/TESTED/ENGINE_SUPPORTED блоки | механизм готов, в поставке 0 штук | ни одной реализации/поддержки не существует; ложные статусы запрещены ТЗ §6 |
| ADAPTIVE selection, Selector, Context, Analyzer, Scanner, Portfolio | поле selection_mode готово | последующие этапы ТЗ §8/§13 |
| Research Identity v2 | интерфейсы подготовлены (паспорт→identity) | H.4; sidecar v1 не изменяется |
| ResearchRunSpec v2 / run_adapter v2 | НЕ создаются | H.4 |
| UI Simple/Advanced, Telegram, веб | только метаданные отображения | ТЗ §3/§9 |
| Exit Engine / exit-исполнение | роли exit_rule и правила описаны структурно | H.10 (EG-1) |

## 5. Блокеры и риски

**BLOCKER для H.3: НЕТ.** Definition/Profile предоставляют всё, что
требуется для создания независимых экземпляров: иммутабельные
документы, полные identity-поля, union-набор ParamSpec, нормализованные
параметры, config_hash, совместимость со Stage A StrategyConfig.

**BLOCKER для H.4: НЕТ.** Паспорт — готовый источник
definition_sha256/block_catalog_version/блок-версий; profile_hash/
config_hash/params_profile_ref вычисляются уже сейчас; канонизация
байтово совпадает с принятой; sidecar v1 не тронут.

Открытые вопросы, УНАСЛЕДОВАННЫЕ без изменения (ведутся в
BLOCKERS_AND_OPEN_QUESTIONS.md H.1.1, H.2 их не решает и не закрывает):
B1 (research2), B2 (origin для пользовательских конфигураций — H.2
использует 'regression_harness' и НЕ вводит новых значений), B5
(хеш кодовых стратегий — паспорт закрывает вариант (а) для
definition-стратегий), B7 (ADX-семантика — задокументирована в записи
блока), B8/EG-1 (exit-интеграция), PL-1…PL-7. Новых блокеров H.2 не
добавило; замечание владельцу: при первой загрузке H.2 в GitHub
перечень якорей дополнится строкой stage_h2_accepted (правило «новая
строка»).

## 6. Проверка качества реализации

* 160/160 тестов зелёные (A:26, B:19, C:26, D:13, E:17, F:13, G:10,
  H:12, I:15, J:9) — H2_TEST_REPORT.md;
* AST-скан безопасности 28 исходников — чисто (H2_SAFETY_REPORT.md);
* принятые тесты Stage A + G.2 (78) зелёные в одном окружении с H.2;
* примеры поставки валидны против кода (группа J);
* документация отражает реализацию: каждый документ ссылается на
  конкретные модули/функции/тесты.

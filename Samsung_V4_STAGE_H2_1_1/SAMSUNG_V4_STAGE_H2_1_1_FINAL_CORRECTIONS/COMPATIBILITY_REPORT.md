# STAGE H.2.1.1 — COMPATIBILITY REPORT

Дата: 2026-11-30 (UTC).
Изменение этапа: единственный файл `strategy_definitions/model.py`
(нормализация `blocks` в `__post_init__`). Публичный API не изменён.

Метод: для каждого из 8 контрактов H.2 (перечень — как в проверках
совместимости H.2.1) указано, затронуто ли поведение, и каким
набором тестов это покрыто в прогонах H2_REGRESSION_REPORT.md §2
(все наборы — на интегрированном коде С ИСПРАВЛЕННЫМ модулем).

## 1. Восемь контрактов H.2

| # | Контракт | Затронут H.2.1.1? | Доказательство совместимости |
|---|---|---|---|
| 1 | **Strategy Definition** (`DefinitionDocument`, `from_mapping`, `DefinitionStore`) | Поведение штатного пути НЕ изменено; прямой конструктор теперь нормализует blocks (требование ТЗ) | Группа A H.2 + D1 H.2.1 (18) + группы A–F H.2.1.1 (30): SHA золотой якорь MATCH; повторная загрузка идентична |
| 2 | **Parameter Profile** (`ParameterProfile`, `ProfileStore`, `validate_profile`) | НЕТ (файл не менялся) | Группа B H.2 + профильные тесты D3 H.2.1: pass; profile_hash/config_hash — MATCH |
| 3 | **Block Registry** (`BlockRegistry`, каталог 31 блок) | НЕТ | Группа C H.2: pass; catalog_sha256 — MATCH |
| 4 | **Strategy Passport** (`build_passport`, `verify_passport`, `verify_passport_sha256_integrity`) | Косвенно: builder читает `document.blocks` (итерация/сортировка по `instance_id`) — работает с пересозданными frozen-элементами без изменений | Группа D H.2 + D2 H.2.1 (16): pass; passport_sha256 — MATCH; самопроверка SHA паспорта — pass |
| 5 | **Active Selection** (`SelectionRecord`, store) | НЕТ | Группа E H.2 + D3 H.2.1: pass |
| 6 | **Stage A Bridge API** (`compat/stage_a_bridge.py`, якорь `ACCEPTED_STRATEGY_API_SHA256`) | НЕТ (мост и `candidate/strategy_api.py` не менялись) | Группа I H.2 (15 тестов, включая проверку якоря SHA): pass на обеих версиях Python |
| 7 | **Каноническая сериализация** (`validators/canonical.py`, canonical JSON, `definition_sha256`) | НЕ изменена: `as_dict()` собирается из тех же значений полей | Золотые якоря definition/passport/profile/config/catalog — MATCH (5/5 на 3.12.16 и 3.11.6); тест E2: сериализация прямого пути == from_mapping == золотой SHA |
| 8 | **Persistence API** (`save_definition`/`load_definition_file`, примеры) | НЕТ | Группа J H.2: pass; повторная загрузка (F1–F3 H.2.1.1) даёт идентичный документ |

## 2. Публичные поверхности, проверенные на неизменность

* `DefinitionDocument.from_mapping(mapping)` — код не изменён (diff
  `diffs/diff_strategy_definitions_model_h211.diff`); поведение —
  золотой якорь definition_sha256 MATCH.
* `DefinitionDocument.as_dict()/material_payload()/definition_sha256()/
  block_by_instance()/definition_level_param_names()/
  definition_level_param_spec()/entry_exit_summary()` — не изменены.
* `BlockInstance` — тот же frozen dataclass с теми же полями;
  изменения только в том, что в `blocks` документа попадают
  ПРОВЕРЕННЫЕ пересозданные экземпляры.
* `BlockRole`, `ConditionOperator`, константы `MAX_*`, `*_KEYS` —
  без изменений.
* `strategy_definitions/__init__.py`, `validate.py`, `store.py` —
  не менялись (не входят в поставку).
* Пять других исправленных модулей H.2.1
  (`validators/immutability.py`, `strategy_passports/builder.py`,
  `parameter_profiles/model.py`, `block_registry/model.py`,
  `active_selection/model.py`) — не менялись и не включались в
  поставку H.2.1.1.

## 3. Наблюдаемые типы

Тип поля `document.blocks` при обоих путях создания теперь СТРОГО
`tuple` (для штатного `from_mapping` это было верно и раньше —
`tuple(blocks)` передавался в конструктор; для прямого пути это
исправление дефекта). Потребители H.2 используют `document.blocks`
только итерацией/`sorted(...)`/`len()`/индексацией — все операции
чтения для tuple совместимы (подтверждено полным прогоном 160+58
тестов H.2/H.2.1 без единой правки их кода).

Единственное НАБЛЮДАЕМОЕ отличие — на прямом пути создания: попытки
записи в `blocks` теперь отклоняются (AttributeError/TypeError), а
некорректные элементы отклоняются в момент создания объекта
(`DefinitionError`). Это и есть цель ТЗ H.2.1.1; на штатный путь
`from_mapping` (парсинг/сторы/мост) это не влияет — там blocks всегда
был валидным tuple.

## 4. Python 3.11.6 — команда воспроизведения

Прогон выполнен фактическим CPython 3.11.6 (pytest 9.2.0) в песочнице
разработки. На любой машине с интерпретатором 3.11.6 проверка
воспроизводится так:

```bash
python3.11 --version               # Python 3.11.6
cd Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY
python3.11 -m pytest tests/ -q     # -> 159 passed, 1 skipped
cd ../../../Samsung_V4_STAGE_H2_1/SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS
python3.11 -m pytest tests/ -q     # -> 58 passed
cd ../../../Samsung_V4_STAGE_H2_1_1/SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS
python3.11 -m pytest tests/ -q     # -> 30 passed
```

Фактический вывод — в H2_REGRESSION_REPORT.md §2. Синтаксис
исправленного модуля совместим с 3.11 (использованы только
конструкции, допустимые в H.2.1: f-строки, dataclasses,
`types.MappingProxyType`, аннотации в строковом виде);
явная проверка `python3.11 -m py_compile strategy_definitions/model.py`
в составе стенда 3.11.6 — успешна (модуль компилируется и полностью
выполняется всеми 248 тестами стенда: 159+1 skip (H.2) + 58 (H.2.1) +
30 (H.2.1.1)).

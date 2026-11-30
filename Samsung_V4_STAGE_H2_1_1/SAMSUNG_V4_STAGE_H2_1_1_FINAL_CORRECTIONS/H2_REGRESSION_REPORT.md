# STAGE H.2.1.1 — REGRESSION REPORT (H.2 / H.2.1 / H.2.1.1)

Дата: 2026-11-30 (UTC).

## 1. Конфигурация прогонов

Стенд = фактическое состояние репозитория на `31e45016...` (реальный
клон GitHub) + интеграция исправлений в папку H.2 (ровно как в
INTEGRATION_INSTRUCTIONS.md) + поставка H.2.1.1 в
`Samsung_V4_STAGE_H2_1_1/SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS/`.

| Версия Python | pytest | Стенд |
|---|---|---|
| 3.12.16 | 9.0.2 | `h211_stage_312` |
| 3.11.6 | 9.2.0 | `h211_stage_311` (точная копия стенда) |

Та же изоляция, что в H.2/H.2.1: никаких чтений окружения, сети,
внешних путей; мост Stage A находит `candidate/strategy_api.py`
поиском предков (якорь SHA проверяется тестами группы I при каждом
прогоне).

## 2. Сводка прогонов (обе версии Python)

| # | Набор | Команда (от стенда) | Ожидание | 3.12.16 | 3.11.6 |
|---|---|---|---|---|---|
| 1 | H.2 (исходные 160 тестов) | `cd Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY && python -m pytest tests/ -q` | 159 passed + 1 skipped | **159 passed, 1 skipped** (0.89s) | **159 passed, 1 skipped** (0.95s) |
| 2 | H.2.1 (58 тестов) | `cd Samsung_V4_STAGE_H2_1/SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS && python -m pytest tests/ -q` | 58 passed | **58 passed** (0.41s) | **58 passed** (0.35s) |
| 3 | H.2.1.1 (30 новых тестов) | `cd Samsung_V4_STAGE_H2_1_1/SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS && python -m pytest tests/ -q` | 30 passed | **30 passed** (0.21s) | **30 passed** (0.17s) |

Требование ТЗ §6 п.1–3 выполнено. Единственный skip —
`tests/test_h_determinism.py::test_stage_e_canonicalization_parity`,
причина: `pytest.skip("historical_engine (Stage E) недоступен в ...")`
— тот же единственный environmental-skip, что и в прогонах H.2.1
(ожидание ТЗ H.2.1.1 §6 п.2 «159 passed + 1 skipped» совпадает
точно); ни один тест не удалён и не ослаблен.

## 3. Новые тесты H.2.1.1 (30) — соответствие сценариям ТЗ §3

| Группа | Тесты | Сценарий ТЗ §3 |
|---|---|---|
| A (S1) | `test_h211_a1_blocks_list_normalized_to_immutable_tuple`, `test_h211_a1b_blocks_elements_are_new_frozen_instances`, `test_h211_a2_tuple_input_also_normalized` | blocks-список в прямом конструкторе не оставляет изменяемый список (`type(...) is tuple`, элементы — новые frozen `BlockInstance`) |
| B (S2) | `test_h211_b1_append_blocked`, `test_h211_b2_extend_blocked`, `test_h211_b3_index_assignment_blocked`, `test_h211_b3b_explicit_setitem_attr_blocked`, `test_h211_b4_slice_assignment_blocked`, `test_h211_b5_list_like_methods_blocked`, `test_h211_b6_block_instance_field_assignment_blocked`, `test_h211_b7_blocks_attribute_reassignment_blocked`, `test_h211_b8_in_place_concatenation_blocked` | append/extend/индекс/срез/pop/insert/clear/remove/sort/reverse/поле блока/присваивание поля/+= — каждая мутация: точный тип исключения (AttributeError/TypeError/FrozenInstanceError) + состояние до == состоянию после |
| C (S3) | `test_h211_c1_source_list_external_mutation_no_effect` | append/замена/clear/pop исходного списка извне — документ не меняется (4 последовательных внешних мутации, состояние после каждой == снимку до) |
| D (S4) | `test_h211_d1_mutable_instance_id_rejected` … `test_h211_d9_rejection_leaves_no_document` (9 тестов) | некорректный BlockInstance (изменяемое `instance_id`/`block_id`, не-SemVer версия, строка вместо `BlockRole`, dict вместо BlockInstance, дубликат, пустой blocks, не-последовательности, None, генератор) — точный тип `DefinitionError` + содержимое сообщения; частично валидный документ не создаётся |
| E (S5) | `test_h211_e1_from_mapping_sha_matches_h2_golden_anchor`, `test_h211_e2_direct_constructor_same_sha_as_from_mapping`, `test_h211_e3_serialization_stable_plain_json`, `test_h211_e4_blocks_order_and_meaning_preserved`, `test_h211_e5_deep_freeze_mechanics_unchanged` | from_mapping сохраняет прежнюю сериализацию и SHA (золотой якорь); прямой конструктор даёт сериализационно идентичный документ; порядок/смысл блоков сохранены; механика H.2.1 (deep_freeze/jsonable_copy) не изменена |
| F (S6) | `test_h211_f1_reload_from_as_dict_preserves_identity`, `test_h211_f2_reload_from_direct_constructor_as_dict`, `test_h211_f3_blocks_list_path_reload_identity` | повторная загрузка через `as_dict()` сохраняет идентичность (SHA, полный сериализованный вид, blocks равны по содержанию) |

Все 30 тестов проверяют конкретное состояние до/после (стабильный
JSON-вид `full_state`/`canonical_blocks`); `assert True` отсутствует;
любое исключение считается доказательством ТОЛЬКО вместе с проверкой
состояния и точного типа.

## 4. Золотые SHA-якоря H.2 (ТЗ §6 п.4)

Прямая проверка (скрипт `h211_golden_check.py` — эквивалент якорных
проверок D4 H.2.1) на интегрированном коде С ИСПРАВЛЕННЫМ модулем
H.2.1.1:

| Якорь | Золотое значение (H.2) | 3.12.16 | 3.11.6 |
|---|---|---|---|
| definition_sha256 | `a826eba6fd8330b5ab080b0efed6587e876be48d0ae767807be84528a19df59b` | MATCH | MATCH |
| passport_sha256 | `dcffb4b63ab7ff543e1bab34d5c15c9039a26812cb93bcebccbbc16db9465357` | MATCH | MATCH |
| profile_hash | `8e1f53efb814b37b416b89c131fa23eb55af49fdcfb2ed87307f11b235f83afc` | MATCH | MATCH |
| config_hash | `e1eb7f6a3415352c7ab195f94953580fd41c0d5fddaf09680e2873c7bafbb606` | MATCH | MATCH |
| catalog_sha256 | `39bc800aed4013db39517ca56e04cdd2cd204963c762b5d5233f9065308a6fdc` | MATCH | MATCH |

Дополнительно якорные проверки D4 (8 тестов `test_h21_d4_determinism.py`,
входящих в 58 тестов H.2.1) прошли на обеих версиях Python.

## 5. Python 3.11.6 (ТЗ §6 п.5)

Прогон выполнен фактическим интерпретатором 3.11.6
(`/work/py3116/venv311`, сборка CPython 3.11.6, pytest 9.2.0):
30 + 58 + 159+1 — все зелёные (см. §2). Результат честный, без
фальсификации; команда воспроизведения приведена в
COMPATIBILITY_REPORT.md §4.

## 6. Доказательство «тесты выполняются против исправленного модуля» (ТЗ §6)

Три независимых доказательства:

1. **Fail-closed гейт 2** (`tests/conftest.py::_h211_blocks_gate`):
   на старом модуле H.2.1 (без исправления blocks) весь запуск
   H.2.1.1 падает ДО выполнения тестов:
   ```
   pytest.UsageError: H.2.1.1: мутация blocks ПРОШЛА (append по списку
   внутри «неизменяемого» DefinitionDocument) — ИСПРАВЛЕННЫЙ МОДУЛЬ НЕ
   УСТАНОВЛЕН. ... Тесты отключены (fail-closed).
   ```
   Зафиксировано фактически: `collected 0 items / 0 errors` — тестов
   нет; 30 тестов выполняются только после установки исправленного
   модуля.
2. **Негативный прогон без гейта** (те же 30 тестов, гейт отключён
   только для демонстрации, модуль H.2.1 — старый):
   **23 failed, 7 passed**. Падают ровно те группы, которые проверяют
   исправление: A1, A1b, B1–B8 (9), C1, D1–D9 (9), F2, F3. Проходят
   только не зависящие от дефекта пути (A2, E1–E5, F1).
   Это доказывает: тесты обнаруживают именно дефект, а не «что-нибудь».
3. **Прогон на исправленном модуле**: те же 30 тестов — 30 passed
   (обе версии Python).

## 7. Отсутствие деградации других наборов

| Набор H.2 (до H.2.1.1 / после) | Результат |
|---|---|
| Группа A — definitions | без изменений, pass |
| Группа B — profiles | без изменений, pass |
| Группа C — registry | без изменений, pass |
| Группа D — passports | без изменений, pass |
| Группа E — selection | без изменений, pass |
| Группа F — isolation | без изменений, pass |
| Группа G — safety | без изменений, pass |
| Группа H — determinism | без изменений, pass (1 environmental skip) |
| Группа I — Stage A bridge (15 тестов, якорь SHA strategy_api.py) | без изменений, pass |
| Группа J — persistence/examples | без изменений, pass |
| H.2.1 D1–D4 (58) | без изменений, pass |

Ни один старый тест не удалён, не ослаблен и не изменён — папка
`tests/` H.2 и H.2.1 не трогалась (NO_CHANGES_PROOF.txt §4).

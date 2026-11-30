# STAGE H.2.1 — H.2 REGRESSION REPORT

Дата: 2026-11-30 (UTC)

## 1. Сводка

Исходный набор тестов H.2 (все 10 файлов, 160 тестовых функций)
выполнен на ИНТЕГРИРОВАННОМ состоянии (H.2 + corrected_modules).
Результат ИДЕНТИЧЕН базовому прогону H.2 на НЕизменённом коде:

| Прогон | Код | Python | Результат |
|---|---|---|---|
| Базовый (до исправлений) | 173a8f81, без интеграции | 3.12.16 | 159 passed, 1 skipped |
| Регрессия после интеграции | 173a8f81 + corrected_modules | 3.12.16 | **159 passed, 1 skipped** |
| Регрессия после интеграции | 173a8f81 + corrected_modules | **3.11.6** | **159 passed, 1 skipped** |

Ни один тест не удалён, не ослаблен и не заменён на тавтологию:
изменения в каталоге тестов H.2 отсутствуют (см.
NO_CHANGES_PROOF.txt); регрессия выполняется исходными файлами.

Один и тот же тест пропущен на всех прогонах — `test_h_determinism
parity historical_engine` (test_h_determinism.py:112): parity-тест с
historical_engine (Stage E) недоступен в standalone-окружении H.2 по
конструкции (то же поведение заявлено в H.2_TEST_REPORT.md).

## 2. Постраничная разбивка (совпадает с H.2_TEST_REPORT.md)

| Группа | Файл | Тестов | Статус |
|---|---|---|---|
| A. Definitions | test_a_definitions.py | 26 | PASS |
| B. Profiles | test_b_profiles.py | 19 | PASS |
| C. Registry | test_c_registry.py | 26 | PASS |
| D. Passports | test_d_passports.py | 13 | PASS |
| E. Selection | test_e_selection.py | 17 | PASS |
| F. Isolation | test_f_isolation.py | 13 | PASS |
| G. Safety | test_g_safety.py | 10 | PASS |
| H. Determinism | test_h_determinism.py | 12 | 11 PASS + 1 SKIP |
| I. Stage A bridge | test_i_stage_a_bridge.py | 15 | PASS |
| J. Persistence/examples | test_j_persistence_examples.py | 9 | PASS |
| **Итого** | | **160** | **159 PASS + 1 SKIP** |

## 3. Протоколы

### 3.1 Python 3.12.16 (системный)

```
=== [1] H.2 regression suite (integrated code) ===
159 passed, 1 skipped in 0.90s

=== [2] H.2.1 new tests ===
58 passed in 0.40s
```

### 3.2 Python 3.11.6 (uv-сборка cpython-3.11.6)

```
=== [1] H.2 regression suite (integrated code) ===
159 passed, 1 skipped in 0.94s

=== [2] H.2.1 new tests ===
58 passed in 0.39s
```

## 4. Новые тесты H.2.1 (58)

| Группа | Файл | Тестов | Сценарии ТЗ H.2.1 §7 |
|---|---|---|---|
| D1. Definition | test_h21_d1_definition.py | 17 | D1.1–D1.7 + вложенность 3–5 уровней + fail-closed |
| D2. Passport | test_h21_d2_passport.py | 15 | D2.1–D2.9 (включая stale-SHA §5.3) |
| D3. Прочие объекты | test_h21_d3_other_objects.py | 18 | независимость Profile/Registration/Selection/Endorsement/Registry |
| D4. Детерминизм | test_h21_d4_determinism.py | 8 | canonical JSON, все 5 хешей, reload-цикл, freeze-прозрачность |
| D5. Регрессия | (этот раздел) | — | полная регрессия H.2 на 2 версиях Python — PASS |

## 5. Расхождение тестовых отчётов H.2 (ТЗ §8.3)

Факт (проверено подсчётом `def test_` в файлах и прогоном pytest):

* `tests/test_i_stage_a_bridge.py` содержит **15** тестов;
* фактический прогон группы I — **15 passed**;
* `H2_TEST_REPORT.md` (H.2) указывает **15** — СООТВЕТСТВУЕТ факту;
* `STAGE_A_PUBLIC_API_COMPATIBILITY.md` (H.2) в заголовке раздела 5
  указывает «18 тестов» — НЕ соответствует факту (устаревший счётчик
  при составлении документа).

Разрешение (по ТЗ §8.3): старая папка H.2 задним числом НЕ
редактировалась. Все отчёты H.2.1 используют ЕДИНОЕ подтверждённое
число: **группа I = 15 тестов, все пройдены**. Расхождение задокументировано
здесь; исправление STAGE_A_PUBLIC_API_COMPATIBILITY.md в папке H.2
относится к владельцу (рекомендация: заменить «18» на «15» при
следующем разрешённом изменении папки H.2).

## 6. Утверждение «тесты не ослаблены»

* Все 160 исходных тест-функций H.2 присутствуют в дереве без
  изменений (git diff пуст; NO_CHANGES_PROOF.txt §3).
* Проверки конкретных значений сохранены (например,
  `payload["supported_engines"] == []` из test_d_passports.py
  выполняется против ИСПРАВЛЕННОГО кода и проходит — совместимость
  обеспечена FrozenList, а не правкой теста).
* Новые тесты H.2.1 не содержат `assert True`/tautology: каждая
  проверка либо утверждает конкретное состояние (значения, длины,
  equality), либо проверяет БЛОКИРОВКУ мутации с контролем того, что
  состояние НЕ изменилось (mutation_blocked/assert_plain_json в
  tests/conftest.py).

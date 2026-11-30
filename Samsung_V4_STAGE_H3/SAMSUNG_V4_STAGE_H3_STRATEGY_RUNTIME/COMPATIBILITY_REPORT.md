# SAMSUNG V4 — STAGE H.3 (точечные корректировки H.3.1) — COMPATIBILITY REPORT
# Совместимость с принятыми контрактами (ТЗ H.3 §13, §16.14/§16.15)

## 1. Вывод

Совместимость сохранена полностью: H.3 использует ПРИНЯТЫЕ контракты
H.2 без дублирования, не изменяет их исходники, не ломает совместимость
Stage A API и не затрагивает G.2 Research Identity v1 и исторические
sidecar-контракты. Регрессия всех принятых тестов зелёная без
изменений.

[H.3.1] Точечные корректировки НЕ затронули ни один файл предыдущих
этапов: все изменения — внутри папки поставки H.3 (strategy_runtime,
runtime_test_blocks, tests, документация). Контракты H.2 (Definition,
Profile, Passport, Registry, validators) не изменены — SHA-якоря
подтверждены повторно (PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt).

## 1.1 [H.3.1] Совместимость форматов H.3 (внутренних)

* Схема состояния поднята runtime_state_v1 -> runtime_state_v2 и
  runtime_snapshot_v1 -> runtime_snapshot_v2 (добавлено обязательное
  поле event_stream_epoch, усилены инварианты). Это ВНУТРЕННИЕ форматы
  этапа H.3 — предыдущие этапы их не используют; автоматической
  миграции нет (fail-closed, StateVersionMismatch), прецедент ТЗ §12.
* Контракт события расширен обязательными полями execution_run_id и
  stream_epoch. Внешних потребителей контракта события вне H.3 на
  момент корректировки нет (адаптеры источников событий — будущие
  этапы), поэтому изменение обратно-несовместимо только для
  snapshot-артефактов v1 самой поставки H.3 (см. выше).
* Модель жизненного цикла (7 статусов, 15 переходов) НЕ изменялась;
  изменена только политика restore_snapshot (документирована в
  STATE_AND_LIFECYCLE_SPECIFICATION §1.5).

## 2. Использование принятых контрактов H.2 (без альтернатив)

| Контракт H.2 | Как используется в H.3 | Тест |
|---|---|---|
| DefinitionDocument | принимает RuntimeManager/RuntimeInstance без обёрток; definition_hash — принятый definition_sha256() | test_runtime_uses_accepted_h2_contracts |
| ParameterProfile | принимается валидированным через validate_profile H.2; нормализация значений — Stage A | тот же + test_profile_validation_uses_stage_a_config_hash |
| StrategyPassport | проверка verify_passport H.2 при создании экземпляра (fail-closed) + собственные проверки strategy/version/definition_sha256 | test_tampered_passport_rejected, test_passport_of_other_definition_rejected |
| BlockRegistry (спецификации) | источник истины о статусах/контрактах блоков; реестр реализаций H.3 ссылается на него при регистрации | test_e_registry.py |
| validators.* (canonical, immutability, ids, persistence, require, errors) | повторно используются напрямую (canonical JSON, deep_freeze, штампы, ID-паттерны) — никаких дублирующих утилит | AST-тест test_no_duplicate_contract_classes_in_h3_sources |

Запрет дублирования проверяется автоматически: в исходниках H.3 нет
классов DefinitionDocument / ParameterProfile / StrategyPassport /
BlockRegistry / BlockRegistration (test_i_compat.py::
test_no_duplicate_contract_classes_in_h3_sources).

## 3. Разрешение зависимостей (раскладка репозитория)

Ожидаемая раскладка (tests/conftest.py, детерминированный поиск предков):

```
<корень репозитория>/
├── Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED/   # принятая база (4df57c1b…)
├── candidate/                                 # принятый Stage A
└── Samsung_V4_STAGE_H3/
    └── SAMSUNG_V4_STAGE_H3_STRATEGY_RUNTIME/  # поставка H.3
```

Поиск поддерживает три раскладки (в порядке приоритета):
1. `<предок>/Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED` (корень пакета);
2. `<предок>/Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY`;
3. `<предок>/Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY` (исходная раскладка H.2).

Fail-closed гейт conftest: validators/immutability.py присутствует;
импортированный strategy_definitions/model.py физически лежит в базе
и его SHA-256 равен принятому якорю H.2.1.1 (41da2575…0871090).
Stage A мост находит candidate/strategy_api.py через принятый
механизм H.2 (поиск предков + SHA-якорь 94330280…33d3ee) — без
изменений.

## 4. Stage A API совместимость

* H.3 НЕ импортирует Stage A напрямую и НЕ создаёт вторую систему
  валидации параметров: значения проверяются принятым кодом H.2
  (validate_profile → compat.stage_a_bridge → strategy_api.py);
* config_hash/profile_hash в RuntimeInstance — принятые
  (stage A compute_config_hash / canonical sha256 identity payload);
* изменённых файлов Stage A нет (см. PREVIOUS_STAGES_IMMUTABILITY_REPORT).

## 5. G.2 и Stage E

* G.2 Research Identity v1 и sidecar-контракты НЕ изменены и не
  используются H.3 (изменений файлов нет);
* Stage E НЕ изменён; историческая совместимость — через будущий
  адаптер событий (за границей H.3, зафиксировано в
  ARCHITECTURE_REPORT §6).

## 6. Золотые якоря идентичности H.2 (стабильность после H.3)

| Якорь | Значение | Проверка |
|---|---|---|
| definition_sha256 (user_trend_example) | a826eba6fd8330b5ab080b0efed6587e876be48d0ae767807be84528a19df59b | test_definition_hash_matches_passport_and_golden_stability |
| catalog_sha256 (31 блок, записи реестра) | 39bc800aed4013db39517ca56e04cdd2cd204963c762b5d5233f9065308a6fdc | тот же тест |
| strategy_definitions/model.py (файл) | 41da257508c9867862f36947e54f93f9d095202a768cd3250cb3222020871090 | гейт conftest H.3 |

## 7. Регрессия принятых тестов (после реализации H.3)

| Набор | Ожидание | Факт (3.11.6) | Факт (3.12.16) |
|---|---|---|---|
| H.2 (интегрированная база) | 159 passed, 1 skipped | 159 passed, 1 skipped | 159 passed, 1 skipped |
| H.2.1 | 58 passed | 58 passed | 58 passed |
| H.2.1.1 | 30 passed | 30 passed | 30 passed |
| H.3 (новые, после H.3.1, включая финальную корректировку журнала) | все | 150 passed | 150 passed |

## 8. Совместимость с предыдущими поставками H.2.x

Поставка H.3 — НОВАЯ самостоятельная папка; файлы H.2/H.2.1/H.2.1.1
не заменяются и не перезаписываются. Интеграция — только размещение
папки H.3 рядом с интегрированной базой (TEST_RUN_INSTRUCTIONS §2).

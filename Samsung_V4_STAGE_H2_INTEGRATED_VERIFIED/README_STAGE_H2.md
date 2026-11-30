# SAMSUNG V4 — STAGE H.2 — README
# USER STRATEGY DEFINITIONS, PARAMETER PROFILES & BLOCK REGISTRY

Реализация первого программного слоя будущей Samsung V4 Multi-Strategy
Platform (ТЗ Stage H.2): машиночитаемые определения пользовательских
стратегий, независимые профили параметров, реестр блоков, детерминированный
Strategy Passport и MANUAL-механизм выбора активного профиля.

Статус: РЕАЛИЗОВАНО И ПРОТЕСТИРОВАНО (160 новых тестов, все зелёные;
принятые тесты Stage A и G.2 — 78 — зелёные без изменений).
Ограничения этапа соблюдены полностью: READ-ONLY по Stage A–G.2 и
candidate, ни одного изменения вне папки H.2, ни сети, ни брокера,
ни ордеров, ни оптимизации.

## 0. Якоря этапа (проверены перед началом работ 2026-11-30)

Свежий read-only клон `https://github.com/cristal-hub/Samsung-V4-BASELINE.git`:

| Объект | Значение | Проверка |
|---|---|---|
| Фактический HEAD (main) | `4be5eb78155b837351b25b7a3caf5cc3d5805a2c` | `git ls-remote` + клон; совпадает с ТЗ §1 («последний проверенный HEAD H.1.1») |
| HEAD tree | `080069e7dfb57366876649bdc07a7a2075d83d00` | `git rev-parse HEAD^{tree}` |
| Расхождение с ТЗ | НЕТ | HEAD равен ожидаемому; H.2 стартует легально |

Полная таблица якорей (правило H.1.1 §5 — ссылаться целиком):

```
baseline_initial            884cefd6f12a99f6adc14b5ed4c9eeda21d32e04
stage_a_2_1_accepted        103d22d34d483fbb7179d1fef07dd0e24b51dfcd
stage_b_1_accepted          e413c5bd6bdec436ffd7aeece4c28b5e969c6306
stage_c_1_accepted          ee5080828dc71af5091d172568c7f6072c91196a
stage_e_1_accepted          b6bcc5bc1e49a753d5903884b3d446471d7073d0
stage_f_accepted            7ab2b360388535914a9e3206890860d67dd17fb8
stage_g_accepted            bfe8f54ee19c69a94d5b126c9e166ee8e467a8fd
repo_head_after_stage_g1    674182f729aecfc9157900c69bf57ed9148d37b4
stage_g2_accepted           ec0ab4353fec92b759a695d293b178973f2e3b66
repo_head_after_stage_h1    83513501e9a7bafdd4e29969f9df66e5f040c4c5
repo_head_after_stage_h1_1  4be5eb78155b837351b25b7a3caf5cc3d5805a2c   <- фактический HEAD
```

Все 11 SHA существуют и являются коммитами (`git cat-file -t` = commit).
H.2 добавляет в таблицу ровно одну строку (последнюю) и не изменяет
существующие SHA (правило BASELINE_AND_G2_ANCHOR_CORRECTION.md §5).

## 1. Что реализовано (и что — сознательно нет)

| Компонент | Статус | Где |
|---|---|---|
| Strategy Definition (strategy_definition_v1) | РЕАЛИЗОВАН: строгая структурная валидация, ссылки на реестр, definition_sha256 | `strategy_definitions/` |
| Parameter Profile (parameter_profile_v1) | РЕАЛИЗОВАН: несколько профилей на definition, валидация значений ТОЛЬКО через публичный API Stage A | `parameter_profiles/` |
| Block Registry + начальный каталог (31 блок, 8 семейств) | РЕАЛИЗОВАН: регистрация, конфликты, статусы, endorsements, catalog_sha256 | `block_registry/` |
| Strategy Passport (strategy_passport_v1) | РЕАЛИЗОВАН: детерминированная сборка + fail-closed сверка с definition | `strategy_passports/` |
| Active Selection (MANUAL) | РЕАЛИЗОВАН: иммутабельный append-only журнал, scopes GLOBAL/INSTRUMENT | `active_selection/` |
| Display Metadata (ТЗ §9) | РЕАЛИЗОВАНО: полный набор 8 полей, вне definition_sha256 | `strategy_definitions/model.py`, `validators/materiality.py` |
| JSON Schema (5 схем) | РЕАЛИЗОВАНО (информативные; авторитетная валидация — Python) | `schemas/` |
| Примеры Definition/профилей/паспорта/selection | РЕАЛИЗОВАНО (валидны по построению, с content_sha256) | `examples/` |
| Simple/Advanced UI, Telegram, веб, SaaS | НЕ РЕАЛИЗОВАНО (запрещено ТЗ §3/§9) | — |
| ADAPTIVE selection, Market Context, Analyzer, Scanner, Portfolio | НЕ РЕАЛИЗОВАНО (контракт записи уже совместим) | — |
| Исполнение блоков (Runtime), торговая логика | НЕ РЕАЛИЗОВАНО (H.3/H.5); fixture-блоки не являются торговой моделью | — |
| Research Identity v2 | НЕ РЕАЛИЗОВАНО (H.4); подготовлены интерфейсы (см. HISTORICAL_COMPATIBILITY.md) | — |

## 2. Структура пакета

```
SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY/
├── README_STAGE_H2.md                        (этот файл)
├── STRATEGY_DEFINITION_SCHEMA.md             (ТЗ §16.2)
├── PARAMETER_PROFILE_SCHEMA.md               (ТЗ §16.3)
├── BLOCK_REGISTRY_SPECIFICATION.md           (ТЗ §16.4)
├── STRATEGY_PASSPORT_SPECIFICATION.md        (ТЗ §16.5)
├── ACTIVE_SELECTION_SPECIFICATION.md         (ТЗ §16.6)
├── PARAMETER_DISPLAY_METADATA.md             (ТЗ §16.7)
├── HISTORICAL_COMPATIBILITY.md               (ТЗ §16.8)
├── STAGE_A_PUBLIC_API_COMPATIBILITY.md       (ТЗ §16.9)
├── H2_IMPLEMENTATION_REPORT.md               (ТЗ §16.10)
├── H2_TEST_REPORT.md                         (ТЗ §16.11)
├── H2_SAFETY_REPORT.md                       (ТЗ §16.12)
├── NO_CHANGES_PROOF.txt                      (ТЗ §16.13)
├── SHA256_MANIFEST.txt                       (ТЗ §16.14)
├── validators/    — общий слой: ошибки, канонизация, ID, требование
│                    полей, граница материальности, целостность файлов
├── compat/        — МОСТ к принятому публичному API Stage A (единственная
│                    точка зависимости от принятых этапов)
├── block_registry/ — реестр блоков + data/block_catalog_initial_v1.json
├── strategy_definitions/ — Definition-слой
├── parameter_profiles/   — Profile-слой
├── strategy_passports/   — Passport-слой
├── active_selection/     — Selection-слой
├── schemas/       — JSON Schema draft-07 (информативные)
├── examples/      — рабочие примеры с content_sha256
└── tests/         — 160 тестов (группы A–H ТЗ §12 + I/J)
```

Обоснованное отклонение от рекомендуемой структуры ТЗ §3 (одно):
документы размещены в КОРНЕ пакета с точными именами ТЗ §16 — прецедент
поставок Stage G.2/H.1/H.1.1. Добавлен каталог `compat/` (мост к Stage A,
см. §5 ниже); каталог `docs/` не создаётся, чтобы не дублировать
документацию.

## 3. Главный принцип — проверен архитектурно

**Strategy Definition ≠ Parameter Profile ≠ Strategy Runtime.**

* Definition хранит СТРУКТУРУ (блоки, связи, операторы, ограничения) и
  НЕ содержит ни одного значения параметра (литеральные пороги в
  условиях запрещены схемой — только ссылки `operand_param`/`weight_param`
  на объявленные параметры).
* Profile хранит ЗНАЧЕНИЯ и привязан к КОНКРЕТНОЙ стратегии и версии;
  один Definition — несколько независимых профилей (пример поставки:
  3 профиля → 3 разных config_hash).
* Runtime в H.2 отсутствует; H.3 сможет строить экземпляры на этих
  контрактах без переписывания (см. §7).

## 4. Identity (кратко; детали — HISTORICAL_COMPATIBILITY.md)

| Идентичность | Носитель | Источник |
|---|---|---|
| Логика стратегии | `definition_sha256` | SHA-256 canonical JSON МАТЕРИАЛЬНОЙ части definition (display_metadata исключён) |
| Эффективная конфигурация | `config_hash` | РОВНО `strategy_api.compute_config_hash` Stage A (strategy_id + strategy_version + нормализованные параметры) |
| Документ профиля | `profile_hash` | SHA-256 canonical JSON профиля без метаданных created_at/notes |
| Паспорт | `passport_sha256` | SHA-256 canonical JSON паспорта без self-поля |
| Каталог блоков | `block_catalog_sha256` | SHA-256 canonical JSON отсортированных записей реестра |

Канонизация — конвенция Stage E/G.2: `json.dumps(sort_keys=True,
separators=(",",":"), ensure_ascii=True, allow_nan=False)`; байтовый
паритет с `historical_engine.models.canonical_json` проверен тестом
(`test_h_determinism.py::test_stage_e_canonicalization_parity`).
Времени, окружения, путей и секретов в хешах нет (тесты фиксируют).

## 5. Зависимость от Stage A — через мост с SHA-якорем

H.2 валидирует типы/диапазоны/полноту параметров и считает config_hash
ИСКЛЮЧИТЕЛЬНО через публичный API ПРИНЯТОГО `candidate/strategy_api.py`
(ParamSpec, validate_params_against_specs, normalize_params_by_specs,
compute_config_hash, StrategyConfig). Второй системы описания параметров
НЕТ (ТЗ §5).

Мост `compat/stage_a_bridge.py`:
* ищет файл детерминированным списком путей (candidate/ в корне репозитория
  или Samsung_V4_STAGE_{A_2_1,B_1,C_1,D}/candidate/ рядом — раскладка
  GitHub-дерева; окружение не читается);
* проверяет SHA-256 файла по принятому якорю
  `94330280e6c64c84aad8c75f1c4bd2099624b8b477e4e7682646ad266b33d3ee`
  (файл побитово идентичен в снимках A.2.1/B.1/C.1/D);
* изменённый или отсутствующий файл → `BridgeError` (fail-closed,
  никакого fallback-валидатора; перепривязка якоря — явное решение
  владельца, новая строка таблицы).

## 6. Запуск тестов и верификация поставки

Предусловие: распаковать ZIP в КОРЕНЬ репозитория (рядом с `candidate/`
или принятыми папками этапов), Python 3.11.6/3.12.16, pytest ≥ 7.

```bash
# 1. Тесты H.2 (160)
python -m pytest SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY/tests -q

# 2. Принятые тесты не задеты (пример: Stage A API + G.2 identity)
python -m pytest candidate/tests/test_stage_a_strategy_api.py \
                  candidate/tests/test_research_run_spec.py \
                  candidate/tests/test_research_identity.py -q

# 3. Примеры валидны против кода (входит в тесты:
#    test_j_persistence_examples.py::test_shipped_examples_are_valid)
```

Фактический прогон поставки: Python 3.12.16 | pytest 9.0.2 —
`160 passed in ~2s` (H.2) и `78 passed` (Stage A + G.2 research subset).
Подробности — H2_TEST_REPORT.md.

## 7. Готовность к H.3 / H.4

* **H.3 (Strategy Runtime)**: Definition/Profile иммутабельны, глубоко
  заморожены, имеют полные identity-поля (definition_sha256, config_hash,
  profile_hash, список требуемых ParamSpec) — Runtime может создавать
  независимые экземпляры на основе `(definition, profile)` без правки
  H.2. Открытые вопросы H.3 (lifecycle, владелец позиции) в H.2 не
  блокируются.
* **H.4 (Research Engine v2)**: паспорт — единственный источник
  definition_sha256 для identity v2 (как заложено RESEARCH_IDENTITY §5
  H.1.1); profile_hash/config_hash/профильные привязки готовы к
  переносу в identity core v2; канонизация байтово совпадает с
  принятой. Research Identity v2 в H.2 НЕ реализована (и не объявлена
  реализованной).
* BLOCKER для H.3/H.4: НЕТ (см. H2_IMPLEMENTATION_REPORT.md §блокеры).

## 8. Ограничения честности (что H.2 НЕ заявляет)

1. Ни один блок каталога не является реализованным/протестированным/
   поддерживаемым движком: все 31 — SPECIFIED. Статусы IMPLEMENTED/
   TESTED/ENGINE_SUPPORTED в поставке отсутствуют; механизм повышения
   статусов проверен тестами на fixture-блоках.
2. Fixture-стратегия `user_trend_example` — архитектурный пример формата,
   НЕ торговая модель; её параметры произвольны внутри доменов и не
   являются согласованными торговыми настройками (ТЗ §5).
3. supported_engines паспорта в H.2 всегда `[]`
   (engine_support_status=NOT_PROVEN) — совпадение с реальным состоянием.
4. JSON Schema-файлы информативны; авторитетная валидация — Python.
5. Тест canonicalization-parity с Stage E выполняется в окружении с
   собранным candidate; в standalone-окружении — skip с явной пометкой
   (не подмена: конвенция одинакова, паритет проверен в каноническом
   прогоне поставки).

# SAMSUNG V4 — STAGE H.1 — RESEARCH IDENTITY DESIGN

Идентичность исследовательского запуска для пользовательских стратегий.
READ-ONLY аудит: документ проектный. База — принятая идентичность
Stage G.2 (research/identity_sidecar.py) + Stage E (report.py) + Stage G
(strategy_profiles).

## 1. Что уже зафиксировано принятой идентичностью (G.2)

Identity core (research/identity_sidecar.py:55-118) содержит:

| Поле | Источник | Покрытие требования ТЗ H.1 §4E |
|---|---|---|
| `spec_fingerprint` | SHA-256 канонического ResearchRunSpec (run_spec.py:156-165) | полный набор настроек spec |
| `engine_profile_id`/`engine_profile_version`/`engine_profile_hash` | ResolvedProfile (models.py:168-215) | идентификатор профиля Stage G |
| `resolved_config_hash` == `engine_config_sha256` | инвариант resolver.py:123-127, повторная проверка run_adapter.py:338-341 | версия настроек симуляции |
| `legacy_entry_profile` | spec | идентификатор профиля входа (legacy-специфично) |
| `strategy_id`/`strategy_version` | StrategyConfig | идентификатор стратегии |
| `strategy_config_hash` | compute_config_hash (strategy_api.py:541-553) | **полный набор параметров** — любое изменение значимого параметра меняет хеш (доказано тестами Stage A) |
| `figi`/`ticker`/`initial_cash`/`lot_size`/`contract_multiplier` | final EngineConfig | инструмент и стартовые условия |
| `data_sha256` | фид (CandleSeries.data_sha256, models.py:348-357) | источник/версия исторических данных |
| `data_source_id` | spec | описание источника |
| `candle_count` | feed.length | объём данных |
| `calendar` {mode, sha256, coverage_*, session_count} | фид/спека (run_adapter.py:371-383) | календарная идентичность |
| `adapter_version` | ADAPTER_VERSION | версия исследовательского контура |
| `stage_anchors` | run_adapter.py:97-106 | версии принятых этапов (8 коммитов) |
| `identity_core_sha256` | самохеш канонического JSON | единый отпечаток |

Метаданные экземпляра (ВНЕ identity-хеша, правило 3 ТЗ G.2 §7):
`run_id` (RR-метка-16hex, identity_sidecar.py:121-132), `created_at_utc`,
`python_version`, `engine_report` {engine_version, engine_report_run_id,
report_sha256, segment_label} (identity_sidecar.py:135-157).

Правила сопоставимости уже приняты: два результата сопоставимы только
при совпадении data_sha256 + strategy_config_hash + engine_config_sha256
+ календарной идентичности (identity_sidecar.py:23-25); отсутствие
data_sha256 не подменяется фиктивным значением (run_adapter.py:134-147).

## 2. Что покрывается автоматически и что нужно добавить

Требования ТЗ H.1 §4E построчно:

| Требование | Статус | Механизм |
|---|---|---|
| идентификатор стратегии | ГОТОВО | `strategy_id` в identity core |
| версия логики стратегии | ЧАСТИЧНО | `strategy_version` — СТРОКА, объявленная пользователем; целостность не проверяется. **Требуется дополнение: `strategy_definition_sha256`** (§3) |
| полный набор параметров | ГОТОВО | `strategy_config_hash` (изменение любого параметра → другой хеш) |
| версия исследовательского движка | ГОТОВО | `engine_report.engine_version` = "historical_engine_stage_e_v1" (models.py:22, report.py:156); `adapter_version` — версия контура |
| источник и версия исторических данных | ГОТОВО | `data_source_id` + `data_sha256` (контентный хеш серии = «версия» данных) |
| таймфрейм | ЧАСТИЧНО | входит в engine_config_sha256 через `expected_candle_interval_seconds` (models.py:388, :509), но НЕ явным полем. **Требуется: явное поле `expected_candle_interval_seconds` в identity core / spec v2** для читаемости и раннего отказа |
| период исследования | ЧАСТИЧНО | `candle_count` + в отчёте start/end_index и first/last_candle_timestamp (report.py:160-165); для run_segments — в bundle_id. **Требуется: явные `period_start`/`period_end` (ISO) в spec v2 и identity core** |
| настройки комиссий и проскальзывания | ГОТОВО | входят в engine_config_sha256 (canonical_dict models.py:498-500); для читаемости можно продублировать явными полями (решение — B6) |
| воспроизводимость/сопоставимость | ГОТОВО | правила §1 + детерминированные тесты G.2 |

## 3. Дополнение: strategy_definition_sha256

Ключевой пробел для пользовательских стратегий: `strategy_version` —
декларативная строка. Два профиля с одинаковыми параметрами, но РАЗНОЙ
логикой (изменился definition.json, версия строки не изменена) дали бы
одинаковый strategy_config_hash — ложную видимость сопоставимости.

Решение (проект v2):

* для декларативных стратегий: `strategy_definition_sha256` = SHA-256
  канонического содержимого definition.json (файл артефакта);
* для кодовых стратегий: SHA-256 канонизированного исходного текста
  модуля стратегии (или принудительная дисциплина: definition обязателен
  и для кодовых стратегий как машиночитаемый паспорт — вопрос B5);
* размещение: (а) новое поле `strategy_definition_sha256` в identity core
  v2; (б) в `StrategyConfig.metadata` при сборке конфигурации — тогда
  хеш попадает в атрибуцию автоматически;
* правило сопоставимости v2: два прогона сопоставимы только при
  совпадении ВСЕХ четырёх хешей §1 + strategy_definition_sha256.

Это расширение sidecar (research2-слой), НЕ изменение формата отчёта
Stage E и НЕ изменение sidecar v1 (обе схемы остаются как приняты;
версия схемы v2 — `research_run_identity_v2`).

## 4. Научно-честные правила идентичности v2 (сводка)

1. **Одинаковые входы → одинаковые identity-хеши.** Повторный запуск
   с теми же (strategy_definition, params, sim_profile, данные,
   календарь, сегмент) даёт идентичный identity_core_sha256 —
   свойство уже проверено тестами G.2
   (test_same_inputs_same_identity_hashes) и сохраняется;
2. **run_id может различаться** (метка времени) — правило 2 G.2;
3. **время не входит в конфигурационные хеши** — правило 3 G.2
   (activated_at_utc/created_at_utc вне хешей);
4. **изменение хотя бы одного существенного параметра** → другой
   strategy_config_hash → другой identity_core_sha256 → прогоны
   несопоставимы (это и требуется ТЗ §4E);
5. **изменение логики** (definition) → другой strategy_definition_sha256
   → несопоставимы, даже если параметры совпадают;
6. **изменение данных** → другой data_sha256 → несопоставимы; фиксация
   ожидаемого data_sha256 в spec (binding) уже работает
   (run_adapter.py:318-323, тест test_expected_data_sha_binding);
7. **изменение календаря/интервала/политики гэпов** → другой
   engine_config_sha256 (calendar_sha256 входит в canonical_dict,
   models.py:512-513) → несопоставимы;
8. **данные без проверяемой идентичности → отказ прогона** (правило 5 G.2,
   сохраняется дословно);
9. **сопоставимость профиля «против профиля»** — корректна только при
   одинаковых данных, определении стратегии, параметрах и сегментах
   (прецедент STAGE_H_READINESS.md G.1 §2.3).

## 5. Структура sidecar v2 (проект; формат — canonical JSON, как v1)

```json
{
  "schema_version": "research_run_identity_v2",
  "identity_core": {
    "spec_fingerprint": "…",
    "strategy_id": "my_trend_pullback",
    "strategy_version": "1.0.0",
    "strategy_definition_sha256": "…",
    "strategy_config_hash": "…",
    "params_profile_ref": {"profile_name": "aggressive_v2",
                            "profile_version": "2",
                            "content_sha256": "…"},
    "engine_profile_id": "…", "engine_profile_version": "…",
    "engine_profile_hash": "…", "resolved_config_hash": "…",
    "engine_config_sha256": "…",
    "expected_candle_interval_seconds": 300,
    "period_start": "…ISO…", "period_end": "…ISO…",
    "figi": "…", "ticker": "…",
    "initial_cash": "…", "lot_size": 1, "contract_multiplier": "…",
    "data_sha256": "…", "data_source_id": "…", "candle_count": 12345,
    "calendar": {"mode": "PRESENT", "sha256": "…", "…": "…"},
    "adapter_version": "stage_h_research_adapter_v2",
    "stage_anchors": {"…8 коммитов + G.2…": "…"}
  },
  "run_id": "RR-…",
  "created_at_utc": "…",
  "python_version": "…",
  "engine_report": {"report_schema": "samsung_v4_stage_e_report_v1",
                     "engine_version": "historical_engine_stage_e_v1",
                     "engine_report_run_id": "…",
                     "report_sha256": "…", "segment_label": "FULL"}
}
```

Неизменяемые конвенции v1, сохраняемые: canonical JSON (sort_keys,
компактные разделители, allow_nan=False); repr(float) для чисел;
атомарная запись без перезаписи (identity_sidecar.py:165-210);
инвариант resolved_config_hash == config_sha256; отчёт движка v1 не
расширяется — identity живёт в sidecar (граница G.3/G.2 сохраняется).

## 6. Сегменты и сравнимость IS/VALIDATION/OOS

* каждый сегмент — независимый прогон (engine.py:143-148, :213-248):
  собственный отчёт и собственный sidecar, объединённые bundle_id
  (хеш от engine_config_sha256 + strategy_config_hash + data_sha256 +
  список сегментов);
* identity-правило: OOS-отчёт сравним с IS только при том же bundle
  (одинаковые данные/конфигурации/сегмент-границы); различие любого
  хеша делает сравнение некорректным;
* никакой автоподстройки параметров по результатам OOS — архитектурно
  отсутствует (engine.py:17-23, :246-247); интерпретация — ответственность
  пользователя (дисциплина, не механика).

## 7. Чего дизайн СОЗНАТЕЛЬНО не делает

* не встраивает identity в формат отчёта Stage E (принятый контракт —
  отчёт не расширяется; связь через sidecar, как принято в G.2/G.1-G3);
* не вводит «частичную сопоставимость» (если хоть один хеш различается —
  прогоны несопоставимы; серые зоны исключены);
* не хеширует «окружение» (пути, переменные, платформу) — identity
  описывает НАУЧНУЮ конфигурацию прогона; python_version — метаданные,
  не идентичность (как в v1);
* не заменяет stage_anchors: версии принятых исходников остаются частью
  identity (уникальная особенность проекта — результат связан с
  коммитами принятых этапов).

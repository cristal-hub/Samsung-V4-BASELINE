# SAMSUNG V4 — STAGE G.2 — IDENTITY DESIGN

Схема идентификации прогона: identity sidecar (canonical JSON),
правила хешей и сопоставимости (ТЗ §7).

## 1. Структура sidecar

Файл: `<sidecar_dir>/<run_id>.sidecar.json`; содержимое — canonical JSON
(sort_keys, компактные разделители, ASCII, NaN/Infinity запрещены; та же
канонизация, что в принятых Stage E/G — `historical_engine.models
.canonical_json` переиспользуется без дублирования) + перевод строки.

Sidecar = **identity core** (детерминированная часть) + **метаданные
экземпляра** (run_id, created_at_utc, python_version) + **связь с
результатом** (engine_report).

### Identity core (детерминированная часть)

| Поле | Источник (принятый API) |
|---|---|
| `schema_version` | `research_run_identity_v1` |
| `spec_fingerprint` | SHA-256 канонического ResearchRunSpec |
| `engine_profile_id`, `engine_profile_version`, `engine_profile_hash` | `ResolvedProfile` (Stage G) |
| `resolved_config_hash` | `ResolvedProfile.resolved_config_hash` — fingerprint Stage G (calendar=None) |
| `engine_config_sha256` | `EngineConfig.config_sha256()` ФАКТИЧЕСКОЙ конфигурации прогона (включая calendar_sha256) |
| `legacy_entry_profile` | ResearchRunSpec |
| `strategy_id`, `strategy_version`, `strategy_config_hash` | `StrategyConfig` (Stage A `build_regression_config`) |
| `figi`, `ticker`, `initial_cash` (repr), `lot_size`, `contract_multiplier` (repr) | финальная EngineConfig |
| `data_sha256`, `candle_count` | `HistoricalDataFeed` (Stage E) |
| `data_source_id` | ResearchRunSpec |
| `calendar` | {mode, sha256, coverage_start_date, coverage_end_date, session_count} |
| `adapter_version` | `stage_g2_research_adapter_v1` |
| `stage_anchors` | реальные принятые коммиты (§4) |
| `identity_core_sha256` | SHA-256 canonical JSON ядра (вычисляется последним) |

### Метаданные экземпляра (в хеши НЕ входят)

`run_id`, `created_at_utc` (ISO-8601 UTC), `python_version`.

### Связь с результатом (ТЗ §7 правило 6)

```
engine_report:
  report_schema:        samsung_v4_stage_e_report_v1
  engine_version:       historical_engine_stage_e_v1
  engine_report_run_id: report["metadata"]["run_id"]   (детерминированный id движка)
  report_sha256:        report["report_sha256"]        (хеш отчёта движка)
  segment_label:        report["metadata"]["segment_label"]
```

Пример sidecar (метаданные экземпляра заменены плейсхолдерами, длинные
хеши сокращены):

```json
{
  "adapter_version": "stage_g2_research_adapter_v1",
  "calendar": {"coverage_end_date": null, "coverage_start_date": null,
               "mode": "ABSENT", "session_count": null, "sha256": null},
  "candle_count": 200,
  "contract_multiplier": "1.0",
  "created_at_utc": "<timestamp>",
  "data_sha256": "f3c14052c1329ee3af823014d7da8b23…",
  "data_source_id": "synthetic_trend_osc_deterministic",
  "engine_config_sha256": "f9ab4ceba04ecdc6…",
  "engine_profile_hash": "7cb06db2babdb8fe…",
  "engine_profile_id": "BASELINE",
  "engine_profile_version": "1.0.0",
  "engine_report": {"engine_report_run_id": "649e543b36bab974…",
                    "engine_version": "historical_engine_stage_e_v1",
                    "report_schema": "samsung_v4_stage_e_report_v1",
                    "report_sha256": "133477f4168a677f…",
                    "segment_label": "FULL"},
  "figi": "TESTFIGI1",
  "identity_core_sha256": "0a01a5c5f5379dd7…",
  "initial_cash": "100000.0",
  "legacy_entry_profile": "SANDBOX_TEST",
  "lot_size": 10,
  "python_version": "3.11.6",
  "resolved_config_hash": "<sha256, calendar=None>",
  "run_id": "<run_id>",
  "schema_version": "research_run_identity_v1",
  "spec_fingerprint": "<sha256 spec>",
  "stage_anchors": {"baseline_initial": "884cefd6…",
                    "repo_head_after_stage_g1": "674182f7…",
                    "stage_a_2_1_accepted": "103d22d3…",
                    "stage_b_1_accepted": "e413c5bd…",
                    "stage_c_1_accepted": "ee508082…",
                    "stage_e_1_accepted": "b6bcc5bc…",
                    "stage_f_accepted": "7ab2b360…",
                    "stage_g_accepted": "bfe8f54e…"},
  "strategy_config_hash": "1969bbbfa879a775…",
  "strategy_id": "legacy_samsung_v4",
  "strategy_version": "tsclp_v2.0",
  "ticker": "TEST"
}
```

## 2. Правила ТЗ §7 и их реализация

| Правило | Реализация | Тест |
|---|---|---|
| 1. Одинаковые настройки и данные → одинаковые хеши конфигураций | identity core содержит только детерминированные поля; repr(float) для чисел; accepted-хеши | `TestIdentityDeterminism::test_same_inputs_same_identity_hashes` |
| 2. run_id может различаться между запусками | run_id = `RR-<метка времени>-<identity16>`; хеши конфигураций от него не зависят | `test_run_id_may_differ_between_runs` |
| 3. timestamp НЕ в хеше конфигурации | created_at_utc/run_id/python_version вне identity core | `test_no_timestamp_inside_identity_core` |
| 4. отсутствующий data_sha256 не подменяется фиктивным | `_require_feed_data_identity`: без валидного data_sha256 прогон невозможен | `test_data_sha256_is_always_present` |
| 5. данные без проверяемой идентичности → отказ | то же + пустая серия отклоняется принятым фидом | `test_missing_data_is_refused` |
| 6. sidecar однозначно связан с результатом | engine_report.run_id + report_sha256 + дублирующие хеши конфигураций | `TestSidecarResultBinding` |
| Сопоставимость: data_sha256 / strategy_config_hash / engine_config_sha256 / календарная идентичность | все четыре в identity core; различие любого — прогоны не сопоставимы | `TestDataIdentity`, `TestProfileIdentity`, `TestCalendarIdentity` |

## 3. Запись (fail-closed, атомарно)

- каталог `sidecar_dir` обязан СУЩЕСТВОВАТЬ (тихое автосоздание запрещено);
- перезапись существующего sidecar запрещена (коллизия run_id — ошибка);
- запись: временный файл в том же каталоге + `os.replace` (атомарность) +
  fsync;
- сбой записи → `ResearchSidecarError`; прогон без sidecar успешным не
  считается (каждый успешный прогон обязан иметь запись, ТЗ §7).

## 4. Stage anchors (реальные принятые коммиты)

Проверены `git cat-file -t commit` в репозитории Samsung-V4-BASELINE:

| Ключ | Коммит |
|---|---|
| baseline_initial | 884cefd6f12a99f6adc14b5ed4c9eeda21d32e04 |
| stage_a_2_1_accepted | 103d22d34d483fbb7179d1fef07dd0e24b51dfcd |
| stage_b_1_accepted | e413c5bd6bdec436ffd7aeece4c28b5e969c6306 |
| stage_c_1_accepted | ee5080828dc71af5091d172568c7f6072c91196a |
| stage_e_1_accepted | b6bcc5bc1e49a753d5903884b3d446471d7073d0 |
| stage_f_accepted | 7ab2b360388535914a9e3206890860d67dd17fb8 |
| stage_g_accepted | bfe8f54ee19c69a94d5b126c9e166ee8e467a8fd |
| repo_head_after_stage_g1 | 674182f729aecfc9157900c69bf57ed9148d37b4 |

## 5. Сопоставимость и сравнение профилей

Два результата сопоставимы ТОЛЬКО при совпадении:
1. `data_sha256` (одни и те же данные);
2. `strategy_config_hash` (одна и та же конфигурация входа Stage A);
3. `engine_config_sha256` (одна и та же конфигурация движка, включая
   календарь);
4. календарной идентичности (`calendar.sha256`, включая часовой пояс).

Сравнение разных профилей Stage G корректно при одинаковых данных и
одинаковой конфигурации входа: profile_id/profile_hash различаются,
engine_config_sha256 различается ровно на изменённые параметры, отчёты
связываются sidecar'ами по общим data/strategy-хешам. Отчёт Stage E не
изменяется; sidecar — отдельный артефакт Stage G.2.

# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

# SAMSUNG V4 — STAGE H.1.1 — RESEARCH IDENTITY AND REPRODUCIBILITY

Идентичность исследования и воспроизводимость (ТЗ H.1.1 §19). READ-ONLY
аудит: документ проектный. База — ПРИНЯТАЯ идентичность Stage G.2
(research/identity_sidecar.py, `ec0ab435…`), которая НЕ переписывается.

## 1. Наследуемое ядро (Stage G.2, проверено по коду)

Identity core v1 (identity_sidecar.py:55-118) содержит: spec_fingerprint,
engine_profile_id/version/hash, resolved_config_hash == engine_config_sha256,
legacy_entry_profile, strategy_id/strategy_version/strategy_config_hash,
figi/ticker/initial_cash/lot_size/contract_multiplier, data_sha256,
data_source_id, candle_count, calendar {mode, sha256, coverage_*, session_count},
adapter_version, stage_anchors (8), identity_core_sha256.

Конвенции (сохраняются дословно): canonical JSON (sort_keys, компактные
разделители, ASCII, allow_nan=False); repr(float); время/окружение/секреты
вне хешей (run_id и created_at_utc — только метаданные, правило 3 G.2);
data_sha256 обязательна и не подменяется (run_adapter.py:134-147);
перезапись sidecar запрещена; атомарная запись.

## 2. Пятиуровневая идентичность платформы (ТЗ §19)

| Уровень | Состав | Хеш-носитель |
|---|---|---|
| Идентичность СТРАТЕГИИ | strategy_id, strategy_version, definition_hash, каталог/версии блоков, param_specs, strategy_config_hash (параметры) | strategy_config_hash + strategy_definition_sha256 (новый) |
| Идентичность ИНСТРУМЕНТА | figi, ticker, лот, множитель, источник/версия данных, таймфрейм | поля identity + data_sha256 |
| Идентичность ИССЛЕДОВАНИЯ | режим выбора (manual/adaptive), версии селектора/контекста/анализатора/сканера, конфигурация портфеля, издержки, период, сегменты, версия Research Engine, stage_anchors | identity core v2 |
| Идентичность ПОЗИЦИИ | owner (strategy_id, config_hash), момент/причина входа, защитные уровни, state_history | PositionRecord (RUNTIME §3) — journal, не hash-only |
| Идентичность ИСПОЛНЕНИЯ | модель исполнения (open(i+1), slippage/commission EngineConfig, gap_policy), исполненные цены | engine_config_sha256 + отчёт (execution_model) |

Разделение уровней запрещает подмену: например, нельзя «воспроизвести
позицию» заново переиспользованием identity стратегии — позиция несёт
СОБСТВЕННУЮ журнальную идентичность.

## 3. Правила сопоставимости (расширение правил G.2)

Два прогона сопоставимы ТОЛЬКО при совпадении ВСЕХ существенных
компонентов identity v2:

```
data_sha256 (данные) + calendar identity + strategy_definition_sha256
+ strategy_config_hash + engine_config_sha256 + period/segments
+ режим выбора + selector/анализатор/сканер версии (для платформенных
прогонов) + portfolio config (для портфельных прогонов)
```

Если хотя бы один различается — прогоны НЕСОПОСТАВИМЫ (серых зон нет;
прецедент identity_sidecar.py:23-25). «Частичная сопоставимость» не
вводится.

## 4. Расширение identity core до v2 (проект; sidecar v1 не изменяется)

Добавляемые поля (ТЗ §19):

| Поле | Источник | Комментарий |
|---|---|---|
| strategy_definition_sha256 | хеш канонического definition.json (или паспорта кодовой стратегии — вопрос B5 H.1) | защита от «изменил логику, не изменив версию» |
| block_catalog_version | версия каталога блоков | любая смена блока = другая identity |
| params_profile_ref {name, version, content_sha256} | профиль пользователя (H.1 switching design §2-3) | прослеживаемость до файла профиля |
| expected_candle_interval_seconds | EngineConfig (явное дублирование для читаемости — B6 H.1) | таймфрейм |
| period_start / period_end | ISO метки сегмента (из данных, не из системного времени) | период исследования |
| universe/selector/context/analyzer/scanner versions | версии платформенных компонентов | только в платформенных прогонах (для одиночных — None, ЯВНО) |
| mode_of_selection | MANUAL / ADAPTIVE | ТЗ §19 «режим выбора стратегий» |
| portfolio_config_sha256 | хеш портфельной конфигурации | для портфельных прогонов |
| commission_rate / slippage_rate (явные дубли) | EngineConfig | читаемость (решение B6: НЕ дублировать — вопрос остаётся открытым; текущая рекомендация — только таймфрейм+период) |
| research_engine_version | версия слоя v2 | версия Research Engine (ТЗ §19) |
| stage_anchors (10) | расширенный перечень (+G.2 ec0ab43, +H.1 8351350) | см. BASELINE_AND_G2_ANCHOR_CORRECTION §5 |

Не добавляются: системное время, пути, платформа, секреты, python_version
(метаданные, как в v1).

## 5. Strategy Passport (ТЗ §17, машинно-читаемый)

```json
{
  "schema_version": "strategy_passport_v1",
  "strategy_id": "my_trend_pullback",
  "strategy_version": "1.0.0",
  "family": "pullback",
  "definition_sha256": "…",
  "block_catalog_version": "…",
  "param_specs": [ /* ParamSpec-дубли паспорта */ ],
  "allowed_engines": ["historical_stage_e", "platform_virtual"],
  "activation_mode": "REGRESSION_ONLY",
  "constraints": { "requires_calendar": true, "long_only": true },
  "description_blocks": [ /* какие блоки и зачем — объяснимость */ ]
}
```

Паспорт — ЕДИНСТВЕННЫЙ источник definition_sha256 для identity v2;
несовпадение паспорта и definition — отказ (fail-closed).

## 6. Воспроизводимость как свойство (ТЗ §19)

1. **одинаковые входы → одинаковые identity-хеши** (уже тест G.2
   test_same_inputs_same_identity_hashes; сохраняется для v2);
2. **run_id различается** между запусками (метка времени — метаданные);
3. **любое изменение существенного параметра → другой хеш →
   несопоставимость** (ТЗ §19: «любая материальная смена параметров
   должна быть отражена в identity» — обеспечивается config_hash +
   definition_hash + portfolio/config хешами);
4. **воспроизведение конкретного прогона**: sidecar + spec v2 + данные
   (data_sha256 binding) + якоря этапов → повторный прогон обязан дать
   побитово совпадающий отчёт (report_sha256 сверяется) — без какой-либо
   зависимости от ТЕКУЩИХ настроек пользователя (всё из артефактов);
5. **изоляция экземпляров**: память-only состояние + свежие компоненты +
   атрибуция (STRATEGY_RUNTIME §7) — утечка состояния между
   экспериментами исключена и проверяется тестами;
6. **независимость от скрытых настроек**: никаких чтений окружения/
   файлов вне ЯВНЫХ артефактов прогона (прецедент resolver.py:
   «переменные окружения НЕ читаются»).

## 7. Что остаётся за пределами H.1.1

* реализация identity core v2 (новый слой, H.4 roadmap);
* решение по hashing кодовых стратегий (B5 H.1) — обязательный
  паспорт как вариант (а);
* решение по явным дубли commission/slippage (B6 H.1);
* журнал прогонов (реестр sidecar) как компонент платформы.

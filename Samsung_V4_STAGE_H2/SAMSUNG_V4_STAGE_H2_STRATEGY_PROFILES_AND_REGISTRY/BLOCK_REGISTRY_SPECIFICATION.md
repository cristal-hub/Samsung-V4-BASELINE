# SAMSUNG V4 — STAGE H.2 — BLOCK REGISTRY SPECIFICATION

Спецификация реестра блоков и каталогов. Реализация:
`block_registry/model.py` (записи, семейства, статусы, endorsements),
`block_registry/registry.py` (реестр), `block_registry/catalog.py`
(каталоги + начальный каталог), `block_registry/data/
block_catalog_initial_v1.json` (пакетные данные), информативная JSON
Schema — `schemas/block_catalog_v1.schema.json`.

## 1. КРИТИЧЕСКОЕ РАЗДЕЛЕНИЕ (ТЗ §6)

**Наличие блока в каталоге НЕ означает, что он реализован или
поддерживается историческим движком.** Для H.2 реализованы
инфраструктура реестра, контракты и ограниченный набор тестовых
fixtures; ни торговые алгоритмы семейств (Trend Following, Breakout,
Pullback, Mean Reversion, Volatility Expansion), ни все индикаторы не
реализуются. Неподдерживаемые выходы Stage E не объявляются
реализованными (описания блоков прямо ссылаются на ограничения,
выявленные H.1.1 §8.7).

## 2. Семейства (закрытый перечень из 8, ТЗ §6)

`trend`, `momentum`, `volatility`, `breakout_price_structure`,
`volume`, `entry_confirmation`, `position_management_exit`,
`risk_declaration`.

Блоки и их число РАСШИРЯЕМЫ без смены формата definition (ТЗ §14);
расширение каталога — новый файл-каталог + регистрация (§7).

## 3. Статусы жизненного цикла (строго монотонные)

| Статус | Значение | Правила H.2 |
|---|---|---|
| `SPECIFIED` | контракт и назначение описаны | начальный статус каталога поставки; fixture-записи SPECIFIED запрещены |
| `REGISTERED` | зарегистрирован в каталоге | — |
| `IMPLEMENTED` | есть реальная реализация | обязателен `implementation_ref` |
| `TESTED` | прошёл необходимые тесты | обязателен `implementation_ref` |
| `ENGINE_SUPPORTED` | подтверждена совместимость с КОНКРЕТНЫМ движком | требует `supported=true`, непустой перечень `engines` И запись engine endorsement на КАЖДЫЙ engine_id |

Запрет ложного ENGINE_SUPPORTED (ТЗ §6): статус не присваивается
«просто потому, что блок в реестре»; без endorsements — `RegistryError`.
В поставке H.2 НИ ОДНОГО ENGINE_SUPPORTED нет; механизм проверен
тестами на синтетическом подтверждении (`test_c_registry.py`).

## 4. Engine Endorsement (подтверждение совместимости)

```python
EngineEndorsement(engine_id, endorsement_ref, endorsed_by,
                  endorsed_at_utc)
```

* `engine_id` — идентификатор движка (например, будущий
  `historical_stage_e`); `endorsement_ref` — ссылка на evidence
  (тест/аудит/протокол); `endorsed_at_utc` — метаданные.
* Реестр требует: множество `engines` записи ⊆ множество
  подтверждённых `engine_id` (проверка в register() И promote()).
* Повышение статуса — ТОЛЬКО `promote()`: монотонность (понижение и
  повтор той же ступени запрещены), побитовая неизменность
  МАТЕРИАЛЬНОГО контракта (purpose/inputs/outputs/param_specs/state/
  constraints/fixture); легитимно меняются только status,
  implementation_ref и historical_engine_compatibility (вместе со
  статусом и при полном покрытии endorsements). Изменение контракта =
  НОВАЯ версия блока.

## 5. Запись реестра (ровно эти поля; неизвестные — ошибка)

| Поле | Правила |
|---|---|
| `block_id` | snake_case; версии одного block_id живут параллельно (exact-version ссылки из definition) |
| `block_version` | строгий SemVer; повтор (block_id, version) — ошибка |
| `family` | одно из 8 семейств |
| `purpose` | 1..1024 символов |
| `inputs` / `outputs` | списки строк ≤32 |
| `param_specs` | dict-форма ParamSpec, совместимая с Stage A (name — БЕЗ точек; дубликаты имён — ошибка); валидация ЗНАЧЕНИЙ — не здесь, а Stage A при валидации профилей |
| `required_history_hint` | int ≥ 0 (подсказка объёма истории) |
| `stateful` + `state_requirements` | stateful=true обязан непустой перечень требований; stateful=false с непустым перечнем — противоречие (ТЗ §11: метаданные состояния обязательны; сам Runtime — H.3) |
| `historical_engine_compatibility` | `{supported, engines, notes}`; `supported=true` допустим ТОЛЬКО при статусе ENGINE_SUPPORTED |
| `usage_constraints` | список строк ≤16 |
| `contract_version` | ровно `block_contract_v1` |
| `status` | см. §3 |
| `fixture` | fixture=true принимается только реестром `allow_fixtures=True` (тестовые каталоги не смешиваются с рабочими) |
| `implementation_ref` | обязателен при статусах ≥ IMPLEMENTED |

## 6. Начальный каталог поставки

`block_registry/data/block_catalog_initial_v1.json`:
`schema_version=block_catalog_v1`, `catalog_kind=initial_catalog_v1`,
31 запись, все `status=SPECIFIED`, `fixture=false`. Перечень — точный
список block_id из ТЗ §6:

| Семейство | block_id |
|---|---|
| trend | ema, sma, ma_slope, adx_regime, trend_structure |
| momentum | macd, rsi, roc, stochastic |
| volatility | atr, bollinger, bb_width |
| breakout_price_structure | donchian, local_high_low |
| volume | relative_volume, obv, turnover |
| entry_confirmation | and_group, or_group, mandatory_set, entry_veto, close_candle_confirmation |
| position_management_exit | initial_stop, fixed_target, atr_stop, trailing_stop, break_even, partial_close, time_exit |
| risk_declaration | risk_per_trade, exposure_limit |

Замечания, перенесённые в описания блоков из принятой архитектуры:
* `adx_regime` — stateful=true, семантика ОТЛИЧАЕТСЯ от legacy
  fresh-manager (блокер B7 H.1); при реализации обязательна таблица
  расхождений (прецедент ADX_HYSTERESIS_AUDIT.md G.2);
* exit-блоки atr_stop/trailing_stop/break_even/partial_close/time_exit
  — помечены «НЕ объявлять ENGINE_SUPPORTED до принятия Exit Engine»
  (движок Stage E их не поддерживает — H.1.1 §8.7);
* risk-блоки — ДЕКЛАРАЦИИ, принимаемые/отклоняемые единым Portfolio &
  Risk Manager (принцип 4/5 SAFETY); стратегия не получает механизма
  самостоятельного сайзинга;
* `relative_volume.spike_factor` — `>=0`, `0.0` отключает проверку
  (прецедент schema.py Stage A).

Отпечаток: `catalog_sha256(поставки) =
39bc800aed4013db39517ca56e04cdd2cd204963c762b5d5233f9065308a6fdc`
(SHA-256 canonical JSON отсортированных записей реестра; детерминирован,
входит в паспорт).

## 7. Каталоги и расширение

Каталог — ДОКУМЕНТ (`{schema_version, catalog_version, catalog_kind,
entries}`), реестр — состояние процесса; загрузка ЯВНАЯ
(`load_catalog_into_registry`), автосканирования нет (прецедент явной
регистрации Stage A). `catalog_kind`: `initial_catalog_v1` или
`test_fixtures`; fixture-каталоги отклоняются рабочим реестром.
Расширение (прецедент §5 STRATEGY_BLOCK_CATALOG_AND_CONTRACTS H.1.1):
новый блок = новая запись/каталог + собственные тесты + документация
семантики; принятые файлы не изменяются; до включения —
look-ahead/детерминизм-аудиты (методика STAGE_F_LOOKAHEAD_AUDIT.md).
Стратегия со ссылкой на незарегистрированный блок не компилируется
(fail-closed).

# SAMSUNG V4 — STAGE H.1 — STRATEGY RUNTIME CONTRACT

Единый контракт между Strategy Runtime и Research Engine. READ-ONLY
аудит: документ проектный. Каждое утверждение проверено по принятому
коду (ссылки файл:строки соответствуют состоянию HEAD `674182f…` + G.2).

## 0. Главный вывод

**Единый контракт УЖЕ СУЩЕСТВУЕТ и принят — это контракт Stage A–C
(strategy_api.py + strategy_contracts.py + strategy_state.py).**
Historical Engine (Stage E) исполняет именно его: `BacktestEngine`
принимает ЛЮБУЮ стратегию контракта Stage A аргументом
(historical_engine/engine.py:110-126: `strategy: Strategy`,
`strategy_config: StrategyConfig`). Задача H.1 — не изобрести новый
контракт, а задокументировать существующий как обязательный для всех
пользовательских стратегий и зафиксировать его семантику в
историческом прогоне.

## 1. Интерфейс, который обязана реализовать стратегия

| Элемент контракта | Обязательство стратегии | Принятая реализация/проверка |
|---|---|---|
| Идентичность | атрибуты `strategy_id` (непустой, валидируется Stage B правилами), `strategy_version`, `description`, `activation_mode` | strategy_api.py:953-956; validate_strategy_id (strategy_state.py:181) |
| Описание параметров | `param_specs() -> Tuple[ParamSpec, ...]` — тип, домен, required, без скрытых умолчаний | strategy_api.py:960-962; ParamSpec:614-686 |
| Валидация параметров | `validate_params(params) -> List[str]` — пустой список = валидно; допустимы дополнительные смысловые проверки своей семантики | strategy_api.py:966-976 (базовая проверка по specs) |
| Нормализация | `normalize_params(params) -> dict` — канонические типы для config_hash | strategy_api.py:974-976 |
| Умолчания | `default_params()` — ЛИБО явные значения стратегии, ЛИБО отказ (`StrategyContractError`); скрытая автоподстановка запрещена | strategy_api.py:978-988 (no silent defaults) |
| Конфигурация | `get_config(params, origin, metadata) -> StrategyConfig` — валидация → normalize → `compute_config_hash` | strategy_api.py:992-1017; StrategyConfig:747-870 (frozen, глубокая иммутабельность) |
| Вход | `evaluate_entry(EntrySignalInput, StrategyConfig) -> Signal` | strategy_api.py:1021-1029 |
| Состояние (опционально) | через `StrategyStateManager` Stage B — ключ (strategy_id, FIGI), привязка к config_hash | strategy_state.py:1305+; прямой доступ к файлам/глобальным переменным запрещён |
| Выход | НЕ реализуется стратегией напрямую: стратегический выход = SELL-сигнал, маппинг выполняет `SignalExitEvaluator` | strategy_runner.py:53-103 |

Режим активации: `activation_mode = REGRESSION_ONLY` по умолчанию —
стратегия, не объявившая явно `TRADING_ALLOWED`, не может быть
активирована для торговли (strategy_api.py:22-25, :595-603; реестр
проверяет согласованность, strategies/__init__.py:69-77). ВАЖНО:
исследовательский движок НЕ проверяет activation_mode — исследовать
можно и REGRESSION_ONLY стратегию; `TRADING_ALLOWED` требуется только
торговому контуру (`require_trading_ready`, engine_config.py:306-320).

## 2. Какие данные получает стратегия на каждом шаге (исторический прогон)

Каждая свеча i обрабатывается движком в фиксированном порядке фаз
(event_engine.py:4-24): Фаза 1 — исполнение отложенных решений на
открытии; Фаза 2 — внутрисвечная защита позиции (гэп-стоп → SL → TP;
SL+TP в одной свече → консервативно СТОП + флаг неоднозначности);
Фаза 3 — решение на закрытии.

На Фазе 3 движок строит вход контракта (strategy_runner.py:223-244):

| Поле `EntrySignalInput` | Значение | Источник |
|---|---|---|
| `figi` | `EngineConfig.figi` | models.py:404 |
| `ticker` | `EngineConfig.ticker` | models.py:405 |
| `candles` | pandas.DataFrame со свечами [0..i] ВКЛЮЧИТЕЛЬНО — защитная копия, колонки open/high/low/close/volume, DatetimeIndex | `feed.entry_dataframe_upto(i)`; доступ к будущим свечам ФИЗИЧЕСКИ исключён (data_feed.py:38-41 — «в путь принятия решений не существует метода, выдающего серию целиком») |
| `last_price` | close текущей свечи i | strategy_runner.py:237 |
| `drop_incomplete` | `False` — все свечи кормушки уже закрыты | strategy_runner.py:238 |
| `extra` | пусто (зарезервировано) | strategy_api.py:880-885 |

Свойства подачи данных: строго хронологический порядок; срез растёт
монотонно; повторный вызов на той же свече получает идентичные данные
(детерминизм); данные валидированы фидом при сборке (OHLC-геометрия,
конечность, положительность цен, неотрицательный объём, строго
возрастающие tz-aware метки — data_feed.py:16-24).

В live-боте сейчас передаётся тот же контракт через прямой вызов
`StrategyManager.get_signal(df, price, drop_incomplete=True)`
(main.py:5260) — вне Stage A-контракта; точка монтирования
пользовательских стратегий в live-цикл будет использовать Stage A
обёртку (см. STRATEGY_ARCHITECTURE_PROPOSAL.md §1, слой 5).

## 3. Как возвращается торговый сигнал

Стратегия возвращает `Signal` (strategy_api.py:903-931):

| Поле | Заполнение | Контроль движка |
|---|---|---|
| `strategy_id` | id стратегии | должен совпадать с конфигурацией (engine.py:127-131) |
| `config_hash` | из переданной StrategyConfig | проверяется Stage C (AttributionContext) |
| `direction` | `BUY` / `SELL` / `HOLD` | недопустимое значение = ошибка контракта |
| `reason` | человекочитаемая причина | попадает в diagnostics решения (strategy_contracts.py:867-872) |
| `figi`, `ticker` | инструмент | сверяются |
| `candle_time` | метка последней свечи среза | детерминизм |

Дальнейший путь сигнала: `EntryEvaluationRunner.evaluate` →
`EntryEvaluation` (ALLOWED / NO_SIGNAL / FORBIDDEN / DATA_INSUFFICIENT /
INVALID_STRATEGY_RESULT / EVALUATION_ERROR — strategy_contracts.py:629-724)
→ решение на закрытии → отложенное исполнение на ОТКРЫТИИ следующей
свечи (event_engine.py:97-134). Решение на закрытии последней свечи
сегмента остаётся НЕИСПОЛНЕННЫМ и фиксируется как unresolved
(event_engine.py:249-268).

Выход из позиции: SELL-сигнал маппится в стратегический выход
(`ENTRY_FORBIDDEN → STRATEGIC_EXIT`, reason STRATEGIC_EXIT_SELL_SIGNAL —
strategy_runner.py:74-100); защитный контур (SL/TP уровни позиции) —
отдельный оценщик (strategy_runner.py:106-162); объединение через
Stage C merge (`merge_exit_evaluations`, strategy_contracts.py:1227+).

## 4. Как передаются параметры

Параметры передаются ТОЛЬКО как часть `StrategyConfig` (frozen,
глубоко иммутабельный):

* создание — `strategy.get_config(params, origin=…)`; для legacy —
  закрытый путь `build_regression_config(profile_name)` с
  `origin='regression_harness'` (strategies/legacy_samsung_v4/
  strategy.py:132-160; evaluate_entry отклоняет конфигурации другого
  origin, :186-190);
* для пользовательских стратегий предлагается `origin='research_harness'`
  в исследовательском контуре и `origin='engine'` в торговом
  (engine_config.py:266-268) — вопросы выбора origin см.
  BLOCKERS_AND_OPEN_QUESTIONS.md (B2);
* неизменяемость: `params` хранится в `ImmutableMapping`, значения
  заморожены рекурсивно (strategy_api.py:28-30, A.1); попытка мутации
  невозможна по построению;
* целостность: `config_hash` — SHA-256 канонического JSON
  {config_hash_version, hash_algorithm, strategy_id, strategy_version,
  params} (strategy_api.py:502-553); секреты, окружение, время и порядок
  ключей в хеш НЕ входят;
* привязка риска: RiskPolicy Stage D строится от той же пары
  (strategy_id, config_hash) (risk_integration.py:55-73) — параметры
  стратегии автоматически определяют риск-политику прогона.

## 5. Как сохраняется внутреннее состояние между свечами

* Хранилище: `StateStore` Stage B — ключ (strategy_id, FIGI); состояние
  привязано к config_hash: расхождение → `StateConfigMismatchError`
  (strategy_state.py:129) — смена конфигурации не может «подсмотреть»
  или переиспользовать чужое состояние;
* в историческом прогоне состояние — MEMORY-режим, файлы не создаются
  (strategy_runner.py:199-204: `StateStore(path=None)`), часы
  ИНЪЕЦИРОВАНЫ (метка текущей свечи) — детерминизм и отсутствие
  побочных эффектов на файловую систему;
* жизненный цикл: компоненты прогона создаются заново на каждый
  сегмент (`_build_components`, engine.py:143-148) — состояние стратегии
  НЕ переносится между сегментами/прогонами;
* пользовательская стратегия, которой нужно состояние (например,
  гистерезис ADX), обязана использовать менеджер Stage B — как
  эталонное поведение; прямой пример «антипаттерна» документирован:
  legacy-адаптер создаёт новый `StrategyManager` на каждый вызов
  (strategies/legacy_samsung_v4/strategy.py:246-253), из-за чего
  hysteresis-состояние не переносится (ADX_HYSTERESIS_AUDIT.md G.2 §3:
  «ДА, сбрасывается»). Новые стратегии пишутся с состоянием Stage B,
  и это осознанное отличие семантики от legacy.

## 6. Одинаковая семантика при последовательном историческом прогоне

Гарантии движка, на которые опирается контракт (все приняты и проверены
тестами Stage E/E.1):

1. Фиксированный порядок фаз на каждой свече (event_engine.py:4-24);
2. Никакой зависимости от системного времени: все метки — из данных
   свечей (event_engine.py:20-24; часы инъецированы в Stage B менеджер);
3. Никакой случайности; отсутствие интерполяции/заполнения данных
   (data_feed.py:33-36);
4. Одинаковый результат при повторном запуске с теми же входами
   (проверено тестами Stage E и G.2 `test_repeated_adapter_runs_are_deterministic`);
5. Решения на закрытии исполняются на открытии следующей свечи —
   устранение look-ahead; будущие свечи физически недоступны
   (data_feed.py:38-41);
6. Защитные уровни позиции фиксируются НА ВХОДЕ из EngineConfig
   (execution.py:327-329) и не пересчитываются стратегией.

Требования К СТРАТЕГИИ, вытекающие из контракта:

* детерминированность: запрещены системное время, случайность, сеть,
  обращение к файлам вне Stage B-хранилища, чтение окружения;
* чистота: стратегия не изменяет поданные DataFrame (фид отдаёт копию,
  но контракт требует отсутствия мутаций и во второй раз);
* отсутствие глобального состояния: всё состояние — через Stage B
  менеджер или локальные переменные вызова;
* fail-closed: любая неготовность данных → HOLD/неготовность
  (EntrySignalInput docstring: «недостаток свечей стратегия обрабатывает
  как HOLD/неготовность, а не как ошибку конфига» — strategy_api.py:875-878);
* исключение в evaluate_entry → EVALUATION_ERROR (не крах прогона),
  решение блокируется (strategy_contracts.py:716-724).

## 7. Как обеспечивается изоляция независимых исторических запусков

| Механизм | Где принят | Что изолирует |
|---|---|---|
| Свежие компоненты на сегмент | engine.py:143-148 | портфель, риск-политика, состояние стратегии |
| Memory-only StateStore | strategy_runner.py:203-204 | отсутствие побочных записей; нет файлового канала утечки |
| Привязка состояния к config_hash | strategy_state.py:129 | переиспользование состояния между конфигурациями |
| Атрибуция всех решений (strategy_id, config_hash, FIGI) | strategy_contracts.py:344-382 | смешивание результатов разных конфигураций |
| identity sidecar + engine_report.run_id/report_sha256 | research/identity_sidecar.py:150-157 | однозначная связь результата с идентичностью |
| bundle_id для серии сегментов | engine.py:233-248 | группировка IS/VALIDATION/OOS прогонов |

## 8. Жизненный цикл стратегии в прогоне (сводная последовательность)

```
BacktestEngine(strategy, strategy_config, engine_config, feed)
  └─ на каждый сегмент:
       PortfolioLedger + RiskIntegration(→RiskPolicy) +
       StrategyRunner(StateStore(None), clock=candle) +
       HistoricalExecutionSimulator + EventEngine
       └─ на каждую свечу i в [start, end):
            Фаза 1: исполнение отложенных решений по open(i)
            Фаза 2: внутрисвечная защита (гэп-стоп → SL → TP)
            Фаза 3: begin_candle(i)
                    позиция открыта → exit_decision()
                              (price gate → стратегический оценщик
                               = evaluate_entry(i) → SELL-маппинг;
                               защитный оценщик; Stage C merge)
                    позиции нет → entry_decision()
                              (evaluate_entry(i) → EntryEvaluation)
                    отложенное решение → исполнение на open(i+1)
       └─ отчёт сегмента (report.py: metadata, execution_model,
          risk_integration, account, statistics, costs, reasons,
          gaps, unresolved; run_id, report_sha256)
```

## 9. Контракт в одной таблице (справочник будущего этапа H.2+)

| Вопрос | Ответ контракта |
|---|---|
| Какой интерфейс реализовать? | `strategy_api.Strategy` (7 методов, §1) |
| Какие данные на шаге? | EntrySignalInput: срез [0..i], last_price=close(i), drop_incomplete=False (§2) |
| Как вернуть сигнал? | Signal{direction BUY/SELL/HOLD, reason, config_hash, candle_time} (§3) |
| Как передаются параметры? | StrategyConfig.params (immutable) + config_hash (§4) |
| Состояние между свечами? | Stage B StrategyStateManager, ключ (strategy_id, FIGI), memory в движке (§5) |
| Одинаковая семантика прогона? | детерминизм движка §6.1-6.6 + требования к стратегии §6 (детерминированность, чистота, fail-closed) |
| Изоляция прогонов? | §7 (свежие компоненты, memory-store, атрибуция, sidecar) |

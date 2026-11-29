# SAMSUNG V4 — STAGE G.1 — RECOMMENDED ARCHITECTURE

Рекомендуемая архитектура минимальной безопасной интеграции профилей со
стратегией и историческим движком. Основана на Варианте B
(ARCHITECTURE_OPTIONS.md). РЕАЛИЗАЦИЯ НА ЭТОМ ЭТАПЕ ЗАПРЕЩЕНА — документ
проектный (ТЗ G.1 §1, §9).

## 1. Принцип

**Ничего не менять в принятых этапах; соединять только их публичные,
уже принятые API.** Профили Stage G, контракт входа Stage A и конвейер
Stage E остаются нетронутыми; вся интеграция — НОВЫЙ слой композиции
для исследовательских прогонов (будущий Stage H), плюс sidecar-identity.

## 2. Схема целевого потока (workflow ТЗ G.1 §11)

```
            ┌──────────────────────────────────────────────────────┐
            │ ResearchRunSpec (НОВЫЙ, только у харнеса Stage H)    │
            │  profile_id: "…Stage G профиль…"                     │
            │  legacy_profile_name: SANDBOX_TEST/TECH_CHECK/       │
            │                        CONSERVATIVE                  │
            │  data_ref: детерминированный источник свечей         │
            │  segments: IS / VALIDATION / OOS (SegmentSpec)       │
            └───────────────┬──────────────────────────────────────┘
                            │
      ┌─────────────────────┴─────────────────────┐
      ▼                                           ▼
[ПРИНЯТЫЙ Stage G API]                    [ПРИНЯТЫЙ Stage A API]
strategy_profiles.resolve_profile(id)     LegacySamsungV4Strategy
  → ResolvedProfile (атомарно,             .build_regression_config(name)
    fail-closed, fingerprint)                → StrategyConfig
  → ResolvedProfile.to_engine_config()       (origin='regression_harness',
    → EngineConfig (принятый                  validate+normalize+config_hash)
      конструктор Stage E)
      ▼                                           ▼
      └──────────────┬────────────────────────────┘
                     ▼
        BacktestEngine(strategy, strategy_config,
                       engine_config, feed)          [ПРИНЯТЫЙ Stage E]
                     ▼
        run_full / run_segments (IS/VALIDATION/OOS)  [ПРИНЯТЫЙ Stage E §8]
                     ▼
        отчёты движка (engine_config_sha256 +
        strategy_config_hash внутри)                 [ПРИНЯТЫЙ Stage E]
                     ▼
        НОВОЕ: identity sidecar (canonical JSON):
          {profile identity-block} ∪
          {strategy_config_hash, legacy_profile_name,
           data_sha256, segments, python_version, timestamps}
                     ▼
        Сопоставимость прогонов: профиль связывается с результатом
        по resolved_config_hash == engine_config_sha256 (инвариант
        Stage G) + strategy_config_hash в отчёте; сравнение профилей
        корректно ТОЛЬКО при одинаковых data_sha256 и сегментах;
        OOS — отдельная проверка устойчивости (не подбор параметров).
```

## 3. Точный состав изменений в будущем (когда будет одобрено)

| № | Файл | Статус | Содержание |
|---|---|---|---|
| 1 | `research/__init__.py` | НОВЫЙ | фасад слоя исследования |
| 2 | `research/run_adapter.py` | НОВЫЙ | ResearchRunSpec (frozen), build_research_run(spec): resolve_profile → to_engine_config → build_regression_config → BacktestEngine; fail-closed: оба разрешения ДО создания прогона, без частичных состояний |
| 3 | `research/identity_sidecar.py` | НОВЫЙ | canonical JSON sidecar (конвенция Stage D/E: sort_keys, repr(float)); запись выполняет харнес рядом с отчётом |
| 4 | `tests/test_research_adapter_parity.py` | НОВЫЙ | путь через адаптер == прямой путь (побитово по report_sha256) — прямой аналог §10 Stage G |
| 5 | `tests/test_research_adapter_fail_closed.py` | НОВЫЙ | неизвестный профиль/имя; неизвестные ключи; отказ Stage A-валидации; отсутствие данных; никакого fallback |
| 6 | `tests/test_research_adapter_identity.py` | НОВЫЙ | sidecar детерминирован; без fingerprint нет заявления «профиль применён» |

* Изменяемые ПРИНЯТЫЕ файлы: **НИ ОДНОГО**.
* Новых файлов: 6 (3 модуля + 3 теста).
* Всё детерминировано и офлайн: сеть/брокер/данные не требуются
  (данные задаёт фид; загрузки исторических данных запрещены и на
  этапе реализации не нужны — тесты на синтетических свечах как в
  Stage E/F/G).

## 4. Почему это минимально и надёжно (ТЗ G.1 §12)

1. **Нет дублирования механизмов**: валидация симуляции остаётся в
   Stage E/G, валидация входа — в Stage A, сайзинг — в Stage D,
   исполнение — в Stage E. Адаптер НЕ валидирует сам — только
   композиция и fail-closed последовательность.
2. **Нет универсальной конфигурационной платформы**: ровно один новый
   объект (ResearchRunSpec) с двумя идентификаторами и ссылкой на
   данные.
3. **Контракты Stage A–F не меняются**: origin='regression_harness'
   соблюдён по построению (конфиг входа создаёт сам адаптер Stage A);
   отчёт Stage E не расширяется; Ledger не меняется.
4. **Параметры без потребителя не включаются** (G6/G8): live-only
   лимиты и модельные механики в композицию не входят — граница
   документирована, не маскируется.
5. **Отказы fail-closed без fallback**: любое повреждение профиля или
   имени legacy-профиля останавливает сборку прогона ДО любых
   вычислений; прежние объекты не затрагиваются (свойства унаследованы
   от Stage G/Stage A API).

## 5. Что останется НЕ решённым (честная граница)

| Ограничение | Причина | Куда смотреть |
|---|---|---|
| Вход ограничен 3 legacy-профилями | Новые значения = новая стратегия (ТЗ §11: не подбирать значения) | отдельное решение будущего этапа (кураторский набор в Stage A-контуре или расширение контракта) |
| calendar вне профиля | Решение Stage G (схема v1) | отдельное согласование расширения схемы |
| identity профиля в отчёте — только через sidecar | Формат отчёта Stage E — принятый контракт | опциональное расширение отчёта отдельным решением |
| Live-применение профилей не покрывается | Движок ≠ бот (config.py); принятие профиля ботом — отдельный проект | отдельный этап с собственной приёмкой |
| Дневные лимиты/портфельная экспозиция/частичные исполнения в движке отсутствуют | Принятая модель Stage E (F-матрица NOT SUPPORTED) | учитывать при интерпретации результатов Stage H |

## 6. Критерии приёмки будущей реализации (набросок, не этап G.1)

1. Паритет: прогон через адаптер с (BASELINE, TECH_CHECK) побитово
   равен прямому прогону с make_engine_config + build_regression_config
   (report_sha256) — на 2–3 контрольных сценариях.
2. Все принятые тесты Stage A–G проходят без изменений
   (no-test-loss доказан счётчиками).
3. Fail-closed: 6 негативных сценариев (по одному на каждый отказ
   resolver + отказ build_regression_config) — отказ до создания
   прогона, без частичных объектов.
4. Identity: sidecar содержит полный identity-block + strategy_config_hash
   + legacy_profile_name + data_sha256; детерминирован при фиксированном
   activated_at_utc.
5. Python 3.11.6 — фактический прогон, логи зафиксированы.
6. Stage A–G: SHA-256 — 0 изменений; сеть/брокер/FORCE_TRADE — скан clean.

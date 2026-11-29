# SAMSUNG V4 — STAGE G — STRATEGY PROFILES & PARAMETER SWITCHING

Механизм переключения профилей стратегии: выбор заранее определённых
наборов СУЩЕСТВУЮЩИХ параметров Exit / Risk / Execution (+ обязательный
контекст прогона) без изменения торговой логики и контрактов
Stage A–F. Это ПЕРЕКЛЮЧАТЕЛЬ конфигураций, а не новая стратегия
(ТЗ §8, §11).

## 1. Что поставляется

```
Samsung_V4_STAGE_G/
    README_STAGE_G.md              — этот файл
    ARCHITECTURE_AUDIT.md          — фиксация источников (§2 ТЗ), аудит
                                     поверхностей, обоснование решений
    PARAMETER_INVENTORY.md         — полная инвентаризация параметров
                                     (§3 ТЗ, 11 колонок), зоны live /
                                     Stage A legacy / research
    PROFILE_SCHEMA.md              — схема strategy_profile_v1: состав,
                                     типы, валидация, fingerprint
    PROFILE_SWITCHING_DESIGN.md    — переключение, безопасная точка,
                                     атомарность, identity (§5–7 ТЗ)
    PARITY_REPORT.md               — критическая проверка паритета
                                     (§10 ТЗ) с фактическими
                                     результатами
    TEST_RESULTS.txt               — счётчики, версии Python,
                                     no-test-loss, no-changes
    PYTEST_CANONICAL_LOG.txt       — реальные полные выводы pytest
                                     (tests/, 1312 passed; 3.12.16 и
                                     3.11.6)
    PYTEST_FULL_LOG.txt            — реальные полные выводы pytest
                                     (всё дерево, 1832 passed; обе
                                     версии Python)
    NO_LIVE_NO_NETWORK_PROOF.txt   — скан запрещённых импортов/
                                     паттернов, условия прогонов
    NO_CHANGES_STAGE_A_F_PROOF.txt — SHA-256: 204 файла принятого
                                     состояния Stage A–F — 0 изменений
    SHA256_MANIFEST.txt            — манифест поставки
    candidate/strategy_profiles/   — НОВЫЙ модуль (6 файлов)
    candidate/tests/test_stage_g_* — НОВЫЕ тесты (3 файла, 46 тестов)
```

Только НОВЫЕ файлы (изменений принятых файлов нет). Относительные
пути соответствуют размещению в candidate/.

## 2. Модуль strategy_profiles (§4 ТЗ)

```
candidate/strategy_profiles/
    __init__.py     — фасад: публичный интерфейс, register_profile
    models.py       — ProfileDefinition / ResolvedProfile (frozen),
                      группы параметров, иерархия ошибок
    registry.py     — реестр (дубликат id — ошибка), BASELINE-профиль
    resolver.py     — атомарное разрешение, ACTIVE_STRATEGY_PROFILE,
                      resolve_active_profile
    validation.py   — полнота/типы/значения (пересечение правил
                      Stage E + Stage D), версия схемы
    manifest.py     — canonical JSON, profile_hash,
                      resolved_config_hash (конвенции Stage D/E)
```

Гарантии (проверены 46 тестами): атомарность (никаких частичных
загрузок), fail-closed (все повреждения = отказ запуска), отсутствие
fallback и скрытых каналов (окружение не читается), детерминированные
SHA-256 fingerprint'ы, совместимость решает ПРИНЯТЫЙ конструктор
EngineConfig, паритет BASELINE с исходной конфигурацией.

## 3. Границы профиля (почему только 13 параметров)

Полный аудит — PARAMETER_INVENTORY.md. В профиль включены ТОЛЬКО
параметры исследовательского контура Stage A.2/D/E, безопасно
переключаемые без изменения Stage A–F:

* **Exit**: stop_loss_fraction (0.02), take_profit_fraction (None —
  ЯВНОЕ отключение);
* **Risk**: risk_per_trade_fraction (0.01),
  max_position_notional_fraction (0.5) — единственный источник
  Stage D RiskPolicy в принятой интеграции;
* **Execution**: commission_rate (0.001), slippage_rate (0.0005);
* **Run setup** (обязателен для полноты resolved-снимка): figi,
  ticker, initial_cash, lot_size, contract_multiplier,
  expected_candle_interval_seconds, gap_policy.

НЕ включены: все live-параметры config.py (зона принятых модулей;
потребители main.py/strategy.py/risk_manager.py/execution.py/
screener.py), параметры входа legacy-адаптера Stage A (контракт
params.json/profiles.py закрыт), производные значения (хеши),
данные цикла, календарь Stage E.1, выбор стратегии ACTIVE_STRATEGY.
Каждое исключение задокументировано с причиной в инвентаризации.

## 4. Baseline-профиль (§8 ТЗ)

Ровно ОДИН встроенный профиль `BASELINE` (version "1.0.0") — ТОЧНЫЕ
значения принятой канонической конфигурации Stage E
(tests/stage_e_tools.py::make_engine_config), паритет доказан
тестами §10. Новых значений нет, оптимизации нет, FORCE_TRADE
отсутствует (§1, §8). Тестовые профили (переключение, различие
fingerprint) регистрируются ТОЛЬКО тестами, в поставку не входят и
не являются рекомендациями.

## 5. Как переключать профиль (§5, §6 ТЗ)

```python
# candidate/strategy_profiles/resolver.py
ACTIVE_STRATEGY_PROFILE = "BASELINE"   # ← изменить на нужный profile_id
```

1. Отредактировать константу `ACTIVE_STRATEGY_PROFILE` (или передать
   `resolve_profile("<PROFILE_ID>")` явно в исследовательском прогоне).
2. Перезапустить процесс бота — безопасная точка = старт ДО первого
   цикла. Профиль загружается автоматически и атомарно.
3. Отказы запуска (fail-closed, без fallback): неизвестный id,
   повреждённое объявление, неполнота, неверный тип, недопустимое
   значение, несовместимость — контролируемые исключения; частичных
   загрузок не существует.
4. Переключение посреди цикла НЕ поддерживается (осознанное решение
   ТЗ §6): компоненты принимают EngineConfig только при создании;
   активная позиция и открытые ордера сохраняют первоначальные
   параметры защиты (доказано тестами).

Каждый resolved-снимок несёт identity-блок (§7):
{profile_id, profile_version, profile_hash, resolved_config_hash,
activated_at_utc} — для sidecar-диагностики; формат Ledger/отчёта
Stage E НЕ изменяется (встраивание — зафиксированное предложение
на будущее, отдельно согласовать).

## 6. Паритет (§10 ТЗ) — краткий итог

Профильный путь (BASELINE → to_engine_config) и прямой путь
(make_engine_config) неразличимы: config_sha256 совпадает;
на 5 контрольных сценариях отчёты побитово идентичны
(report_sha256); sizing и исполнение идентичны; литеральные
значения принятого сценария Stage F (exec=100.05, qty=450,
45 лотов, стоп 98.049) воспроизведены. ВЕРДИКТ: PASS — детали в
PARITY_REPORT.md.

## 7. Тесты и Python (§9, §12 ТЗ)

* 46 новых тестов Stage G (profiles 22 / switching 9 / parity 15,
  включая 5 параметризованных сценариев) — детерминированные, офлайн;
* все принятые тесты Stage A–F проходят без изменений;
* канонический: **1312 passed**, полный: **1832 passed** — на
  **Python 3.12.16** и на **Python 3.11.6** (рабочая версия Samsung
  V4, сборка из официального tarball; sha256 зафиксирован), все
  exit code 0; реальные полные выводы — PYTEST_*_LOG.txt;
* no-test-loss: 1786 → 1832, потеряно 0, добавлено ровно 46;
* Stage A–F не изменены: 204 файла сверены SHA-256 — 0 изменений;
* Broker SDK / сеть / Sandbox и реальные ордера / FORCE_TRADE —
  не использовались (скан чист, NO_LIVE_NO_NETWORK_PROOF.txt).

## 8. Критерии приёмки (§14 ТЗ) — чек-лист

* [x] все существующие параметры инвентаризированы
      (PARAMETER_INVENTORY.md, 3 зоны, 11 колонок)
* [x] границы профиля определены обоснованно (каждое включение/
      исключение с причиной)
* [x] профиль загружается атомарно (тесты 9.11)
* [x] переключение безопасно (безопасная точка = перезапуск; защита
      позиции/ордеров — тесты 9.13; восстановление после
      перезапуска — 9.14)
* [x] есть fingerprint конфигурации (profile_hash +
      resolved_config_hash, инвариант с config_sha256)
* [x] есть доказательство parity исходной конфигурации (§10, PARITY_
      REPORT.md)
* [x] все новые тесты проходят (46/46)
* [x] все тесты Stage A–F проходят (1312/1832, 0 failed)
* [x] Python 3.11.6 проверен фактическим запуском (два прогона)
* [x] Stage A–F не изменены (SHA-256, 204 файла)
* [x] нет сетевых и брокерских вызовов (скан clean)
* [x] нет FORCE_TRADE (скан clean; в реестре профилей отсутствует)
* [x] нет изменений торговых правил и значений параметров
      (baseline = точные принятые значения; оптимизации нет)

STATUS: **PASS** — все обязательные пункты выполнены.

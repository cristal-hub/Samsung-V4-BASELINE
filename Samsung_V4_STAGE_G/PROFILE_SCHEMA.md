# SAMSUNG V4 — STAGE G — PROFILE SCHEMA

Спецификация схемы профилей `strategy_profile_v1` (модуль
`candidate/strategy_profiles/`). Схема фиксирует состав, типы,
правила валидации и fingerprint. Состав соответствует
PARAMETER_INVENTORY.md (зона 3.1): только параметры, безопасно
переключаемые без изменения контрактов Stage A–F.

## 1. Состав профиля (13 параметров, ровно; без умолчаний)

### 1.1 Стратегическая группа `strategy_parameters` (§3 ТЗ: Exit / Risk / Execution)

| Ключ | Тип | Допустимые значения | Валидация (источник правила) | Ошибка |
|---|---|---|---|---|
| stop_loss_fraction | float (int→float; bool ЗАПРЕЩЁН) | (0; 1] | EngineConfig._validate_fraction_01 + Stage D RiskPolicy (строго >0, ≤1.0) | ProfileValidationError |
| take_profit_fraction | float или None | (0; 1] или None (ЯВНОЕ отключение TP) | EngineConfig (nullable) | ProfileValidationError |
| risk_per_trade_fraction | float | (0; 1] | Stage D RiskPolicy._validate_fraction (через RiskIntegration) | ProfileValidationError |
| max_position_notional_fraction | float | (0; 1] | Stage D RiskPolicy._validate_fraction | ProfileValidationError |
| commission_rate | float | [0; 1) | EngineConfig._validate_fraction_01(allow_zero) + <1.0 | ProfileValidationError |
| slippage_rate | float | [0; 1) | EngineConfig._validate_fraction_01(allow_zero) + <1.0 | ProfileValidationError |

### 1.2 Группа контекста прогона `run_parameters` (обязательна для ПОЛНОТЫ resolved-снимка: без неё цикл не запускается)

| Ключ | Тип | Допустимые значения | Валидация | Ошибка |
|---|---|---|---|---|
| figi | str | непустая (strip ≠ "") | EngineConfig.__post_init__ | ProfileValidationError |
| ticker | str | непустая | EngineConfig.__post_init__ | ProfileValidationError |
| initial_cash | float | конечное > 0 | EngineConfig._positive (bool запрещён) | ProfileValidationError |
| lot_size | int | > 0 (bool запрещён) | EngineConfig | ProfileValidationError |
| contract_multiplier | float | конечное > 0 | EngineConfig._positive | ProfileValidationError |
| expected_candle_interval_seconds | int или None | > 0 или None | EngineConfig | ProfileValidationError |
| gap_policy | str | ровно "REPORT" или "STRICT" | EngineConfig | ProfileValidationError |

Правила полноты (fail-closed):
* отсутствующий обязательный параметр → ProfileValidationError
  (перечень недостающих в сообщении);
* НЕИЗВЕСТНЫЙ ключ → ProfileValidationError (тихое игнорирование
  запрещено; профили кураторские);
* NaN/Infinity в числовых полях → ProfileValidationError;
* bool как число → ProfileValidationError (правило Stage E/D).

## 2. Версионирование

* `SCHEMA_VERSION = "strategy_profile_v1"` — единственная
  поддерживаемая версия; иная → ProfileValidationError.
* `profile_version` — строка `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`
  (например "1.0.0"); входит в profile_hash.
* `profile_id` — строка `^[A-Z][A-Z0-9_]{0,63}$` (например
  "BASELINE"); реестр допускает ровно одно объявление на id
  (дубликат → RegistryIntegrityError; тихая замена запрещена).

## 3. Канонизация и fingerprint (§4.8 ТЗ)

Конвенции — ТОЛЬКО принятые (никаких новых форматов):
* канонический JSON: sort_keys=True, разделители (",",":"), ASCII,
  allow_nan=False (аналог canonical_json Stage E);
* float → repr() (кратчайшее круговое представление IEEE-754 —
  тот же приём, что Stage D compute_risk_policy_hash и
  EngineConfig.canonical_dict);
* None → null; int → int; str → str.

### 3.1 profile_hash
SHA-256 канонического JSON объявления:
`{"schema", "profile_id", "profile_version", "parameters"}` —
ключи parameters сортируются, значения канонизируются по §3.

### 3.2 resolved_config_hash
SHA-256 канонического JSON РАЗРЕШЁННОГО набора в формате
`EngineConfig.canonical_dict()` (Stage E) с `"calendar_sha256": None`
(календарь схемой v1 не задаётся):
`{figi, ticker, initial_cash, commission_rate, slippage_rate,
stop_loss_fraction, take_profit_fraction, lot_size,
contract_multiplier, risk_per_trade_fraction,
max_position_notional_fraction, expected_candle_interval_seconds,
gap_policy, calendar_sha256}` — float-поля строками repr().

ИНВАРИАНТ (проверяется тестами Stage G, §9.8–9.10):
`resolved_config_hash == ResolvedProfile.to_engine_config()
.config_sha256() == make_engine_config().config_sha256()` для
baseline. Резолвер проверяет инвариант на каждом разрешении;
расхождение → ProfileCompatibilityError (отказ, никакой частичной
загрузки).

### 3.3 Что НЕ входит в fingerprint (осознанно)
* activated_at_utc (метка активации — метаданные §7);
* окружение, время, случайность, секреты, machine-зависимые форматы;
* описание профиля (description — человекочитаемая аннотация;
  изменение описания НЕ меняет fingerprint — профили сравниваются
  по параметрам).

## 4. Структуры (неизменяемые)

* `ProfileDefinition(profile_id, profile_version, parameters,
  description)` — frozen; структура проверяется при создании;
  ЗНАЧЕНИЯ и ПОЛНОТА — только на разрешении (повреждённое объявление
  хранится, но запуск на нём невозможен — §5 ТЗ).
* `ResolvedProfile(profile_id, profile_version, profile_hash,
  resolved_config_hash, activated_at_utc, parameters)` — frozen;
  parameters — неизменяемое отображение (изменение источника после
  разрешения снимок не затрагивает); создаётся ТОЛЬКО резолвером.
* `ResolvedProfile.to_engine_config()` — ПРИНЯТАЯ EngineConfig
  (Stage E) через принятый конструктор (calendar=None);
* `ResolvedProfile.identity_block()` — {profile_id, profile_version,
  profile_hash, resolved_config_hash, activated_at_utc} (§7 ТЗ).

## 5. Базовый профиль поставки

Ровно ОДИН встроенный профиль: `BASELINE` (version "1.0.0") —
точные значения принятой канонической конфигурации Stage E
(tests/stage_e_tools.py::make_engine_config):
stop_loss_fraction=0.02, take_profit_fraction=None,
risk_per_trade_fraction=0.01, max_position_notional_fraction=0.5,
commission_rate=0.001, slippage_rate=0.0005, figi="TESTFIGI1",
ticker="TEST", initial_cash=100000.0, lot_size=10,
contract_multiplier=1.0, expected_candle_interval_seconds=None,
gap_policy="REPORT".

Новых торговых значений нет, оптимизации нет (§8); FORCE_TRADE
отсутствует (§8, §1); инструментальная идентичность TEST-ONLY
унаследована от принятого исследовательского контура — будущий
реальный профиль задаёт figi/ticker в той же схеме без её изменения.

## 6. Иерархия ошибок (fail-closed)

```
ProfileError
├── ProfileStructureError      (повреждённое объявление/идентификация)
├── ProfileValidationError     (полнота/тип/значение/версия схемы)
├── ProfileCompatibilityError  (несовместимость; отказ fingerprint-инварианта)
├── UnknownProfileError        (нет в реестре; fallback ЗАПРЕЩЁН)
└── RegistryIntegrityError     (дубликат id / чужой объект)
```

Любая ошибка = отказ запуска (§5); частично разрешённый снимок
не возвращается никогда (атомарность резолвера).

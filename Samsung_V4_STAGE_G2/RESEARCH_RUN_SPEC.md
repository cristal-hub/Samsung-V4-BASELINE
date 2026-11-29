# SAMSUNG V4 — STAGE G.2 — RESEARCH RUN SPEC

Описание API и полей единого объекта `ResearchRunSpec`
(`candidate/research/run_spec.py`, схема `research_run_spec_v1`).

## 1. Назначение и принцип

`ResearchRunSpec` — единственный вход адаптера `run_research`. Он описывает
ПОЛНЫЙ исторический прогон и не создаёт параллельной системы параметров:

- параметры ДВИЖКА берутся только из профиля Stage G
  (`ResolvedProfile.to_engine_config()`);
- параметры ВХОДА — только из профиля Stage A
  (`build_regression_config(profile_name)`);
- поля spec, совпадающие с полями профиля (figi/ticker/initial_cash/
  lot_size/contract_multiplier), — это ЗАЯВЛЕННАЯ идентичность прогона:
  адаптер сверяет её с разрешённым профилем на ТОЧНОЕ равенство
  (`ResearchCompatibilityError` при расхождении). Спека не может
  переопределить параметры движка.

Все поля обязательны; значений по умолчанию нет (dataclass без defaults,
проверяется тестом `test_spec_fields_have_no_defaults`).

## 2. Поля (ТЗ §5)

| # | Поле | Тип | Валидация | Соответствие ТЗ |
|---|---|---|---|---|
| 1 | `schema_version` | str | строго `research_run_spec_v1` | поле 10 — версия схемы |
| 2 | `engine_profile_id` | str, непустая | профиль обязан существовать (на шаге resolve, fail-closed Stage G) | поле 1 |
| 3 | `legacy_entry_profile` | str | белый список принятого Stage A: `PROFILE_NAMES` = (SANDBOX_TEST, TECH_CHECK, CONSERVATIVE); FORCE_TRADE отсутствует и отклоняется | поле 2 |
| 4 | `figi` | str, непустая, <=64, без управляющих символов | сверяется с профилем и фидом | поле 3 (instrument identity) |
| 5 | `ticker` | str, непустая, <=64 | сверяется с профилем и фидом | поле 3 |
| 6 | `initial_cash` | число > 0, конечное, не bool | сверяется с профилем (repr-равенство) | поле 4 |
| 7 | `lot_size` | int > 0, не bool | сверяется с профилем | поле 5 |
| 8 | `contract_multiplier` | число > 0, конечное | сверяется с профилем | поле 6 |
| 9 | `calendar_mode` | `ABSENT` \| `PRESENT` | режим обязан совпадать с фактическим календарём фида | поле 7 (календарь; объект не дублируется — источник только фид Stage E) |
| 10 | `calendar_sha256_expected` | None или SHA-256 hex (64, нижний регистр) | при ABSENT обязан быть None (противоречие = отказ); при PRESENT опционально фиксирует ожидаемый отпечаток | поле 7 |
| 11 | `data_source_id` | str, непустая, <=128 | описание/идентификатор источника данных | поле 8 |
| 12 | `data_sha256_expected` | None или SHA-256 hex | при задании сверяется с `feed.data_sha256` (расхождение = отказ) | поле 9 (идентификация набора данных) |

## 3. Сборка и валидация

```python
from research import ResearchRunSpec, run_research

spec = ResearchRunSpec(
    schema_version="research_run_spec_v1",
    engine_profile_id="BASELINE",
    legacy_entry_profile="SANDBOX_TEST",
    figi="TESTFIGI1",
    ticker="TEST",
    initial_cash=100000.0,
    lot_size=10,
    contract_multiplier=1.0,
    calendar_mode="ABSENT",              # или "PRESENT"
    calendar_sha256_expected=None,       # или sha256 календаря
    data_source_id="synthetic_deterministic_series",
    data_sha256_expected=None,           # или ожидаемый data_sha256
)
result = run_research(spec, feed, sidecar_dir="existing_dir")
```

- Конструктор валидирует немедленно (`__post_init__` → `validate()`):
  частично валидный spec не существует.
- `ResearchRunSpec.from_mapping(mapping)` — строгая сборка из словаря:
  неизвестный ключ (в т.ч. опечатка и попытка `force_trade`) или
  отсутствующее поле → `ResearchSpecError`.
- Spec — frozen dataclass: мутация после сборки невозможна.

## 4. Fail-closed семантика

| Ситуация | Исключение | Уровень |
|---|---|---|
| Неизвестное/лишнее поле, отсутствующее поле | ResearchSpecError | spec |
| Недопустимый тип/значение любого поля | ResearchSpecError | spec |
| Противоречие ABSENT + expected sha | ResearchSpecError | spec |
| Неизвестный профиль входа (вне белого списка) | ResearchSpecError | spec |
| Неизвестный engine_profile_id | UnknownProfileError (Stage G, без fallback) | resolver |
| Расхождение spec vs разрешённый профиль | ResearchCompatibilityError | adapter |
| Расхождение figi/ticker фида vs spec | ResearchCompatibilityError | adapter |
| calendar_mode != факт фида | ResearchCompatibilityError | adapter |
| calendar_sha256 != ожидаемому | ResearchCompatibilityError | adapter |
| data_sha256 != ожидаемому | ResearchCompatibilityError | adapter |
| Данные без data_sha256 | ResearchCompatibilityError | adapter |
| Несовместимость интервала/gap_policy/календаря фида и конфигурации | EngineConfigError (Stage E.1, принятая) | engine |
| Несовместимость параметров с EngineConfig | ProfileCompatibilityError (Stage G/E) | resolver/adapter |
| Отсутствие данных (пустая серия) | DataFeedError (Stage E, принятый) | feed |
| Каталог sidecar не существует / sidecar уже есть | ResearchSidecarError | sidecar |

При любом отказе sidecar не создаётся; частичного результата нет.

## 5. Отпечаток spec

`spec.fingerprint()` — SHA-256 канонического словаря полей (sort_keys,
компактно, ASCII, без NaN). Детерминирован: одинаковые настройки дают
одинаковый отпечаток. Входит в identity core sidecar
(`spec_fingerprint`). Времени/окружения/случайности в отпечатке нет.

## 6. Чего в spec НЕТ (сознательно)

- Значений параметров движка/стратегии (единственный источник — профили
  Stage G/Stage A; spec только сверяется).
- Объекта календаря (источник — конфигурация фида Stage E; spec
  фиксирует только режим и ожидаемый отпечаток).
- Сегментов IS/VALIDATION/OOS (минимальность; принятый `run_segments`
  доступен харнесу напрямую).
- Любых «режимов исполнения», FORCE_TRADE, live-переключателей.

# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

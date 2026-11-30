# SAMSUNG V4 — STAGE H.2 — TEST REPORT

Реальные результаты автоматических тестов Stage H.2. Никаких
assert-True; все негативные сценарии проверяют КОНКРЕТНЫЙ отказ с
сообщением; fixtures-стратегия является архитектурной (не торговой
моделью) и не выдаётся за реализованную.

## 1. Окружение прогона

| Параметр | Значение |
|---|---|
| Python | 3.12.16 (ENV-2, прецедент прогона G.2; ENV-1/3.11.6 недоступен в текущей сессии песочницы — см. замечание §6) |
| pytest | 9.0.2 |
| Зависимости H.2 | ТОЛЬКО стандартная библиотека (pandas/numpy не требуются слою H.2) |
| Дерево | work-окружение: `<root>/candidate` (canonical-сборка принятых пакетов D+E1+F+G+G2, 221 файл) + `<root>/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY/` — раскладка идентична распаковке поставки в корень репозитория |
| Мост Stage A | принятый candidate/strategy_api.py, SHA-256 `94330280e6c64c84aad8c75f1c4bd2099624b8b477e4e7682646ad266b33d3ee` — проверен каждым прогоном |

## 2. Команды запуска (точные)

```bash
cd <root>                                                    # корень рядом с candidate/
python -m pytest SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY/tests -q --no-header
# фактический результат: 160 passed in 2.12s

# контроль принятых тестов (не задеты):
python -m pytest candidate/tests/test_stage_a_strategy_api.py \
                  candidate/tests/test_research_run_spec.py \
                  candidate/tests/test_research_identity.py -q --no-header
# фактический результат: 78 passed in ~7s
```

Проверка из корня окружения И из каталога пакета — оба варианта зелёные
(conftest добавляет корень пакета в sys.path по абсолютному пути файла;
мост находит candidate детерминированным поиском предков).

## 3. Инвентаризация тестов (160)

| Группа ТЗ §12 | Файл | Тестов | Покрытие |
|---|---|---|---|
| A. Definition | test_a_definitions.py | 26 | загрузка; сериализация/roundtrip; дубликат instance_id; неизвестный блок/версия (fail-closed через реестр); несовместимая schema_version; отсутствующее поле; неизвестные поля (документ/блок); неизвестный оператор; условие на неизвестный экземпляр; условие на exit-экземпляр; operand_param без объявления; operand_param чужого экземпляра; литеральное значение в условии; exit-правило на не-exit экземпляр; несогласование семьи и роли; veto без mandatory; пустой entry_logic; глубина/ширина групп; превышение числа блоков; правила weight_param; display_metadata не меняет hash; 5 материальных изменений меняют hash |
| B. Parameter Profile | test_b_profiles.py | 19 | валидный профиль; 3 профиля → 3 config_hash; профили не мутируют definition; неверный тип; bool-подмена; вне диапазона; отсутствующий обязательный; лишний параметр; NaN; несовпадение strategy_version; несовпадение strategy_id; привязка без значения; привязка на необъявленный параметр; неверный вид привязки; created_at не входит в profile_hash; изменение параметра меняет оба hash; дубликат в store; неизвестный профиль в store; versions_of |
| C. Registry | test_c_registry.py | 26 | регистрация; повторная регистрация; версии одного block_id; неизвестный блок/версия; состав начального каталога (31 id, SPECIFIED, 8 семейств, stateful-согласованность); детерминизм catalog_sha256; изменение отпечатка; запрет ложного ENGINE_SUPPORTED (без endorsements); неполное покрытие engines; механизм ENGINE_SUPPORTED на синтетическом подтверждении; promote без записи; монотонность; запрет изменения контракта через promote; implementation_ref обязателен; supported↔статус согласование; stateful↔requirements; fixture-gating; fixture не может быть SPECIFIED; schema_version каталога; catalog_kind; неизвестный ключ каталога; повторная загрузка каталога; catalog_version; неизвестный ключ записи; get=None |
| D. Passport | test_d_passports.py | 13 | одинаковый definition → одинаковый паспорт; изменение definition; изменение версии блока (новая версия регистрируется явно); изменение реестра меняет catalog hash; изменение существенного параметра → другой config_hash; структура паспорта; честные статусы блоков; verify принимает корректный; reject при подмене definition; reject при подмене реестра; self-hash целостность + reject при подмене; from_mapping строгость; compatible_profiles привязка |
| E. Active Selection | test_e_selection.py | 17 | корректная активация; неизвестная стратегия; неизвестный профиль; неизвестная версия профиля; несовпадение версии definition; ADAPTIVE отклонён; отсутствие назначения = явная ошибка (не случайный профиль); независимые инструменты; приоритет instrument-override; история переключений по порядку; config_hash пересчитан Stage A; иммутабельность записи; валидация scope; write-once store + reload + штамп; каталог должен существовать; время активации не входит в identity; формат now_utc_iso |
| F. Isolation | test_f_isolation.py | 13 | исходный mapping не влияет на профиль; профили не разделяют состояние; попытка мутации params отклонена; definition frozen; reload не меняет источник; независимость объектов; независимые selection разных инструментов; записи реестра frozen; promote не затрагивает другие блоки; канонизация без разделяемых контейнеров; валидация не пишет в источники; as_dict глубокая копия; изоляция кэша моста |
| G. Security / safety | test_g_safety.py | 10 | запрещённые модули (сеть/процессы/брокер/сериализаторы) отсутствуют; чтение окружения отсутствует; exec/eval/compile/__import__ отсутствуют; datetime.now только в метаданной функции; FORCE-free токен-скан; open() только в явных точках; секреты в definition отклоняются; строки-«код» не исполняются; неизвестные ключи профиля отклоняются; ключи движка невозможны в профилях |
| H. Determinism | test_h_determinism.py | 12 | порядок ключей не влияет; ASCII/компактность; NaN/Inf отклоняются; не-JSON типы отклоняются; повторность definition hash; повторность profile hash (включая restore); паспорт пересобирается побитово; catalog sha повторяется; JSON round-trip стабильность (оба hash); паритет канонизации с Stage E (historical_engine.models) в каноническом окружении; sha256-стабильность; float repr-конвенции |
| I. Stage A bridge (доп.) | test_i_stage_a_bridge.py | 15 | locate + SHA; символы API; сигнатурный контроль; ParamSpec roundtrip; неизвестные поля/тип; дубликат имён; делегирование валидации (ок/диапазон/тип); config_hash == Stage A; StrategyConfig сборка + отклонение NaN; SHA-якорь отклоняет подмену; отсутствие файла — отказ с инструкцией; детерминизм search paths; version info; bridge status |
| J. Persistence & examples (доп.) | test_j_persistence_examples.py | 9 | штамп roundtrip; обнаружение повреждения; write-once; definition save/load + повреждение; profile save/load; примеры поставки валидны (definition + 3 профиля → 3 config_hash); паспорт примера совпадает с пересборкой; selection-примеры валидны; store дубликаты/versions |
| **ИТОГО** | | **160** | **все зелёные** |

## 4. Фактический вывод pytest (финальный прогон поставки)

```
........................................................................ [ 90%]
................                                                         [100%]
160 passed in 2.12s
```

Повторный прогон: `160 passed in 2.00s` — стабилен.

## 5. Негативная валидация (сводка)

Все fail-closed сценарии проверены на КОНКРЕТНОЕ исключение с
сообщением (pytest.raises(match=…)): DefinitionError × 16 сценариев,
ProfileError × 12, RegistryError × 14, PassportMismatchError × 3,
SelectionError/NoActiveSelectionError × 9, BridgeError × 5,
PersistenceError × 4 (плюс иммутабельность/TypeError × 5). Ни один
негативный сценарий не «просочился» в валидное состояние.

## 6. Замечание о версиях Python

ТЗ §15 требует указать версии: поставка верифицирована на Python
3.12.16 / pytest 9.0.2. Рабочая версия проекта 3.11.6 (прецедент G.2
ENV-1) в текущей сессии недоступна (бинарник venv вычищен при
переразвертке песочницы); код H.2 использует только stdlib-фичи,
присутствующие в 3.11+ (никаких 3.12-only API), поэтому прогон на
3.11.6 при восстановлении окружения ожидаемо эквивалентен; команда
запуска идентична.

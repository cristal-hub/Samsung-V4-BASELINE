# STAGE H.2.1 — PYTHON COMPATIBILITY REPORT

Дата: 2026-11-30 (UTC)

## 1. Сводка

| Python | Полная регрессия H.2 | Новые тесты H.2.1 | Вердикт |
|---|---|---|---|
| CPython 3.12.16 | 159 passed + 1 skipped | 58 passed | PASS |
| **CPython 3.11.6** | **159 passed + 1 skipped** | **58 passed** | **PASS (реальное исполнение)** |

Требование ТЗ §8.4 («Проверить совместимость на Python 3.11.6; если
среда недоступна — не имитировать запуск») выполнено ПЕРВОЙ частью:
среда 3.11.6 была подготовлена и полный набор тестов выполнен
фактически. Имитации успешного запуска нет.

## 2. Окружение (фактически)

* CPython 3.11.6 — standalone-сборка (uv distribution
  `cpython-3.11.6-linux-x86_64-gnu`), развёрнута в песочнице
  разработки; интерпретатор: `Python 3.11.6` (проверено
  `python --version`).
* pytest 9.2.0 в venv 3.11.6; pytest 9.0.2 на системном 3.12.16.
* ОС: Debian GNU/Linux 13 (trixie), x86_64.
* Код тестировался на ИНТЕГРИРОВАННОМ состоянии H.2 (173a8f81 +
  corrected_modules) в полном репозитарном раскладе (мост Stage A
  находит candidate/strategy_api.py поиском предков).

## 3. Протокол исполнения (3.11.6)

```
$ python --version
Python 3.11.6

$ cd Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY
$ python -m pytest tests/ -v
...
======================== 159 passed, 1 skipped in 0.98s ========================

$ cd ../../SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS
$ python -m pytest tests/ -v
...
============================== 58 passed in 0.41s ==============================
```

(Полные протоколы обоих интерпретаторов — в H2_REGRESSION_REPORT.md.)

Один и тот же skipped-тест на обеих версиях:
`tests/test_h_determinism.py:112` — parity-тест с historical_engine
(Stage E), который в standalone-окружении H.2 недоступен по
конструкции (см. BLOCKERS_AND_LIMITATIONS.md §2). Поведение
идентично заявленному в H.2_TEST_REPORT.md.

## 4. Точные команды для локальной проверки владельцем

```bash
# Гипотеза: репозиторий склонирован, HEAD = 173a8f81c104e8182b7983903a6c0a91e36908d6,
# папка SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS распакована в корень,
# интеграция выполнена (INTEGRATION_INSTRUCTIONS.md).

# Вариант A: системный python3.11 (если установлен):
python3.11 --version                                   # ожидание: Python 3.11.6
cd Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY
python3.11 -m pytest tests/ -v                         # ожидание: 159 passed, 1 skipped
cd ../../SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS
python3.11 -m pytest tests/ -v                         # ожидание: 58 passed

# Вариант B: изолированная установка 3.11.6 через uv (если python3.11 нет):
uv python install 3.11.6
uv venv --python 3.11.6 /tmp/venv3116
uv pip install --python /tmp/venv3116/bin/python pytest
cd Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY
/tmp/venv3116/bin/python -m pytest tests/ -v
cd ../../SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS
/tmp/venv3116/bin/python -m pytest tests/ -v

# Контроль интерпретатора перед прогоном:
/tmp/venv3116/bin/python -c "import sys; print(sys.version_info[:3])"
# ожидание: (3, 11, 6)
```

## 5. Замечания по совместимости

1. Исправленный код H.2.1 использует ТОЛЬКО stdlib, доступный в
   3.11.6: `types.MappingProxyType`, `tuple`-подклассы,
   `dataclasses(frozen=True)`, `object.__setattr__`, `hashlib`,
   `json`, `math`. Никаких синтаксических конструкций, отсутствующих
   в 3.11, не применено (проверено фактическим исполнением).
2. Разница pytest-версий (9.0.2 vs 9.2.0) на результаты не влияет:
   полная сводка идентична на обеих версиях (см. §1).
3. В venv 3.11.6 доступен pyflakes; прогон по исправленным файлам и
   тестам чист, за исключением ШЕСТИ предупреждений о неиспользуемых
   импортах, которые УЖЕ существовали в H.2 (173a8f81) и сознательно
   сохранены для минимальности diff (см. IMPLEMENTATION_REPORT.md §2).

# SAMSUNG V4 — STAGE H.3 (корректировки H.3.1, включая финальную
# корректировку контракта журнала) — TEST RUN INSTRUCTIONS
# Инструкция локального запуска тестов

## 1. Требования

* Python 3.11.6 (основная целевая среда, ТЗ H.3 §16.18) или новее
  (проверено также на 3.12.16);
* pytest (любая свежая версия; поставка проверена на pytest 9.x);
* только stdlib — никаких сторонних зависимостей кроме pytest.

## 2. Раскладка репозитория

Папка поставки размещается В КОРНЕ репозитория рядом с интегрированной
базой H.2:

```
<корень репозитория>/                              # cristal-hub/Samsung-V4-BASELINE, main
├── Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED/       # принятая база (integration commit 4df57c1b…)
│   ├── strategy_definitions/ … validators/ … tests/ …
├── candidate/                                     # принятый Stage A (strategy_api.py)
└── Samsung_V4_STAGE_H3/
    └── SAMSUNG_V4_STAGE_H3_STRATEGY_RUNTIME/      # ЭТА ПОСТАВКА
        ├── strategy_runtime/  runtime_test_blocks/  tests/  …
```

Поиск базы детерминированный (по предкам папки tests/), поддерживаются
также раскладки с вложенной SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_
REGISTRY и исходная папка Samsung_V4_STAGE_H2/… (см.
COMPATIBILITY_REPORT §3).

## 3. Запуск тестов H.3

```bash
cd Samsung_V4_STAGE_H3/SAMSUNG_V4_STAGE_H3_STRATEGY_RUNTIME

python3.11 -m pytest tests/ -q
# ожидание: 150 passed
```

На Python 3.11.6 (проверено владельцем окружение):

```bash
python3.11 --version          # Python 3.11.6
python3.11 -m pytest tests/ -q
```

Прогон отдельных групп:

```bash
python3.11 -m pytest tests/test_a_identity.py -q        # identity
python3.11 -m pytest tests/test_b_lifecycle.py -q       # lifecycle
python3.11 -m pytest tests/test_c_events.py -q          # события
python3.11 -m pytest tests/test_d_state.py -q           # состояние/snapshot/persistence
python3.11 -m pytest tests/test_e_registry.py -q        # реестры блоков, SPECIFIED ONLY
python3.11 -m pytest tests/test_f_isolation.py -q       # ИЗОЛЯЦИЯ
python3.11 -m pytest tests/test_g_determinism.py -q     # ДЕТЕРМИНИЗМ/REPLAY
python3.11 -m pytest tests/test_h_safety.py -q          # fail-closed/безопасность
python3.11 -m pytest tests/test_i_compat.py -q          # совместимость/якоря H.2
```

## 4. Fail-closed гейт интеграции (важно)

Тесты H.3 НЕ выполняются «тихо» против посторонней копии контрактов:
conftest.py проверяет (1) наличие validators/immutability.py в базе,
(2) физическое расположение импортированного
strategy_definitions/model.py внутри базы, (3) его SHA-256 против
принятого якоря H.2.1.1 (41da2575…0871090). При нарушении любого
условия сборка падает с pytest.UsageError ДО выполнения тестов.

## 5. Полная регрессия принятой базы (рекомендуется после H.3)

```bash
cd Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED
python3.11 -m pytest tests/ -q
# ожидание: 159 passed, 1 skipped

cd ../Samsung_V4_STAGE_H2_1/SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS
python3.11 -m pytest tests/ -q
# ожидание: 58 passed

cd ../../Samsung_V4_STAGE_H2_1_1/SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS
python3.11 -m pytest tests/ -q
# ожидание: 30 passed
```

Итого по всем этапам: 397 passed + 1 skipped (159+1 + 58 + 30 + 150).

## 6. Проверка неизменности предыдущих этапов

До и после работы с H.3 (в корне репозитория):

```bash
find Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED -type f \
  -not -path "*__pycache__*" | sort | xargs sha256sum > /tmp/h2_after_h3.sha
# сравнить с контрольными значениями PREVIOUS_STAGES_IMMUTABILITY_REPORT.txt
```

## 7. Контроль манифеста поставки

```bash
cd Samsung_V4_STAGE_H3/SAMSUNG_V4_STAGE_H3_STRATEGY_RUNTIME
sha256sum --check SHA256_MANIFEST.txt
# ожидание: все строки OK
```

## 8. Известные ограничения запуска

* тестам требуется размещение рядом с интегрированной базой (см. §2) —
  автономный запуск поставки невозможно корректно интерпретировать;
* SnapshotStore-тесты создают временные каталоги через pytest tmp_path;
* файлов с сетевыми/брокерскими зависимостями нет — запуск возможен
  на изолированной машине без сети.

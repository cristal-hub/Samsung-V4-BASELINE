# STAGE H.2.1.1 — INTEGRATION INSTRUCTIONS

Дата: 2026-11-30 (UTC).

Инструкция по установке исправления H.2.1.1. Автоматическая замена
файлов при поставке НЕ выполнялась; установка — явный ручной шаг
владельца.

Все пути — РЕАЛЬНАЯ структура репозитория
`cristal-hub/Samsung-V4-BASELINE`, команды выполняются ИЗ КОРНЯ
репозитория:

```
<корень репозитория>/
├── Samsung_V4_STAGE_H2/
│   └── SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY/   # рабочая папка H.2
├── Samsung_V4_STAGE_H2_1/
│   └── SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS/          # поставка H.2.1 (уже в репозитории)
└── Samsung_V4_STAGE_H2_1_1/
    └── SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS/            # поставка H.2.1.1 (после распаковки)
```

Примечание: в командах ниже имя папки поставки H.2.1.1 внутри
`Samsung_V4_STAGE_H2_1_1/` — `SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS`.

---

## 0. Проверка текущего состояния (одной командой)

```bash
ls Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY/validators/immutability.py 2>/dev/null \
  && echo "H.2.1 ИНТЕГРИРОВАН -> выполняйте только ШАГ 2" \
  || echo "H.2.1 НЕ интегрирован -> выполняйте ШАГИ 1 и 2"
```

(На коммите `31e45016` папка H.2 содержит исходные файлы H.2 —
интеграция H.2.1 ещё не выполнялась, поэтому типовой сценарий —
ШАГИ 1 и 2.)

## 1. Интеграция H.2.1 (если ещё не выполнена) — 5 файлов из поставки H.2.1

```bash
H2="Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY"
H21="Samsung_V4_STAGE_H2_1/SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS"

cp "$H21/corrected_modules/validators/immutability.py"    "$H2/validators/immutability.py"        # НОВЫЙ файл
cp "$H21/corrected_modules/strategy_passports/builder.py" "$H2/strategy_passports/builder.py"     # замена
cp "$H21/corrected_modules/parameter_profiles/model.py"   "$H2/parameter_profiles/model.py"       # замена
cp "$H21/corrected_modules/block_registry/model.py"       "$H2/block_registry/model.py"           # замена
cp "$H21/corrected_modules/active_selection/model.py"     "$H2/active_selection/model.py"         # замена
```

ВНИМАНИЕ: `strategy_definitions/model.py` из H.2.1 НЕ копируйте —
его заменяет версия H.2.1.1 (шаг 2).

## 2. Интеграция H.2.1.1 — 1 файл (выполняется ВСЕГДА)

```bash
H2="Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY"
H211="Samsung_V4_STAGE_H2_1_1/SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS"

cp "$H211/corrected_modules/strategy_definitions/model.py" \
   "$H2/strategy_definitions/model.py"                                            # замена
```

Больше НИЧЕГО копировать не нужно. Все остальные файлы H.2 (включая
`strategy_passports/verify.py`, `validators/*`, stores, тесты H.2) и
вся папка H.2.1 остаются без изменений.

## 3. Верификация интеграции

### 3.1 Регрессия H.2 (результат одинаков до/после — сериализация и хеши не менялись)

```bash
cd Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY
python3 -m pytest tests/ -q
# ожидание: 159 passed, 1 skipped
```

### 3.2 Тесты H.2.1 (58)

```bash
cd ../../Samsung_V4_STAGE_H2_1/SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS
python3 -m pytest tests/ -q
# ожидание: 58 passed
```

### 3.3 Новые тесты H.2.1.1 (30)

```bash
cd ../../Samsung_V4_STAGE_H2_1_1/SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS
python3 -m pytest tests/ -q
# ожидание: 30 passed
```

### 3.4 Контроль «тесты выполняются против исправленного модуля»

Тесты H.2.1.1 снабжены ДВУМЯ fail-closed гейтами (tests/conftest.py):
гейт 1 — исправления H.2.1 (validators/immutability.py + вложенная
мутация Definition блокируется); гейт 2 — именно исправление
H.2.1.1 (blocks, переданный прямому конструктору списком, обязан
нормализоваться: append обязан отклоняться). Если исправленный
`strategy_definitions/model.py` НЕ установлен, сборка падает с
`pytest.UsageError` ДО выполнения любого теста:

```
H.2.1.1: мутация blocks ПРОШЛА (append по списку внутри
«неизменяемого» DefinitionDocument) — ИСПРАВЛЕННЫЙ МОДУЛЬ НЕ
УСТАНОВЛЕН. ...
```

«Тихого» прогона против старой версии модуля быть не может.

### 3.5 Золотые якоря (опционально, входит в тесты D4/E1)

```bash
cd ../../Samsung_V4_STAGE_H2_1_1/SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS
python3 -m pytest tests/ -k "golden or e1_" -v
# определение якоря definition_sha256 == a826eba6...59b — pass
```

## 4. Проверка на Python 3.11.6 (если доступен)

```bash
python3.11 --version      # Python 3.11.6
# те же три команды pytest, заменив python3 на python3.11
```

## 5. Откат

Вернуть файл из git (если интеграция уже была закоммичена) либо
повторно скопировать предыдущую версию из `Samsung_V4_STAGE_H2_1/...`
(если H.2.1 интегрировалась в отдельном upload-коммите):

```bash
H2="Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY"
git checkout -- "$H2/strategy_definitions/model.py"   # вернуть версию HEAD
# либо (откат только H.2.1.1 -> H.2.1):
cp "Samsung_V4_STAGE_H2_1/SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS/corrected_modules/strategy_definitions/model.py" \
   "$H2/strategy_definitions/model.py"
```

## 6. Порядок загрузки в репозиторий (для владельца)

1. Загрузить папку `Samsung_V4_STAGE_H2_1_1/` (с
   `SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS` внутри) как НОВУЮ
   папку — обычным «Add files via upload» (по аналогии с H.2.1:
   `Samsung_V4_STAGE_H2_1/...`).
2. Загрузить интегрированные файлы в папку H.2 отдельным
   upload-коммитом (состав — шаги 1–2 выше; на `31e45016` это 6
   файлов: 1 новый `validators/immutability.py` + 5 замен, из них
   `strategy_definitions/model.py` — версия H.2.1.1).
3. После загрузки зафиксировать фактический SHA:
   `git rev-parse HEAD` и проверить
   `git diff 31e45016..HEAD --stat` — должны быть только папка
   `Samsung_V4_STAGE_H2_1_1/` и 6 файлов папки H.2.

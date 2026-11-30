# STAGE H.2.1 — INTEGRATION INSTRUCTIONS

Дата: 2026-11-30 (UTC)

Инструкция по установке исправлений H.2.1. Автоматическая замена
файлов при поставке НЕ выполнялась (ТЗ §3.2); установка — явный
ручной шаг владельца.

---

## 1. Предпосылки

* Репозиторий на коммите `173a8f81c104e8182b7983903a6c0a91e36908d6`
  (H.2). Папка H.2.1 распакована В КОРЕНЬ репозитория:
  `SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS/` лежит рядом с
  `Samsung_V4_STAGE_H2/`.
* Тестовый запуск выполняется с корня репозитория (мост Stage A
  находит `candidate/strategy_api.py` поиском предков — как в H.2).

## 2. Интеграция (копирование 6 файлов)

Выполняется ТОЛЬКО добавлением/заменой ШЕСТИ файлов в папке H.2
содержимым из `corrected_modules/` (полные файлы, НЕ патчи):

```bash
H2="Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY"
H21="SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS"

cp "$H21/corrected_modules/validators/immutability.py"    "$H2/validators/immutability.py"        # НОВЫЙ файл
cp "$H21/corrected_modules/strategy_definitions/model.py" "$H2/strategy_definitions/model.py"     # замена
cp "$H21/corrected_modules/strategy_passports/builder.py" "$H2/strategy_passports/builder.py"     # замена
cp "$H21/corrected_modules/parameter_profiles/model.py"   "$H2/parameter_profiles/model.py"       # замена
cp "$H21/corrected_modules/block_registry/model.py"       "$H2/block_registry/model.py"           # замена
cp "$H21/corrected_modules/active_selection/model.py"     "$H2/active_selection/model.py"         # замена
```

Больше НИЧЕГО копировать не нужно. Остальные файлы H.2 (включая
strategy_passports/verify.py, validators/*, stores, tests H.2)
остаются без изменений.

## 3. Верификация интеграции

### 3.1 Регрессия H.2 (до и после — результат одинаков)

```bash
cd Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY
python3 -m pytest tests/ -q
# ожидание: 159 passed, 1 skipped
```

### 3.2 Новые тесты H.2.1

```bash
cd ../../SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS
python3 -m pytest tests/ -q
# ожидание: 58 passed
```

Тесты H.2.1 снабжены fail-closed гейтом интеграции: если
`validators/immutability.py` отсутствует ИЛИ вложенная мутация
Definition проходит без ошибки (исправления не установлены), сборка
завершается `pytest.UsageError` с инструкцией — «тихого» прогона
против неисправленного кода быть не может.

## 4. Откат

Вернуть 5 файлов из git и удалить 1 новый:

```bash
H2="Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY"
git checkout -- "$H2/strategy_definitions/model.py" \
                "$H2/strategy_passports/builder.py" \
                "$H2/parameter_profiles/model.py" \
                "$H2/block_registry/model.py" \
                "$H2/active_selection/model.py"
rm "$H2/validators/immutability.py"
```

## 5. Порядок загрузки в репозиторий (для владельца)

1. Загрузить папку `SAMSUNG_V4_STAGE_H2_1_INTEGRITY_CORRECTIONS/`
   как НОВУЮ папку (аналогично предыдущим этапам — «Add files via
   upload»).
2. Загрузить 6 интегрированных файлов в папку H.2 (замена 5 + новый
   1) отдельным upload-коммитом.
3. Зафиксировать новый commit SHA в NO_CHANGES_PROOF.txt (строка
   «Новый H.2.1 commit» помечена как «фактический SHA после
   загрузки»).

Примечание: тесты H.2.1 можно запускать и ДО загрузки в GitHub —
локально из корня репозитория (см. §3).

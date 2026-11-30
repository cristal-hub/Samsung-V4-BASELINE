# tests/conftest.py
# SAMSUNG V4 — STAGE H.2.1.1. Фикстуры тестов иммутабельности blocks.
#
# Тесты H.2.1.1 запускаются ПРОТИВ ИНТЕГРИРОВАННОЙ папки H.2
# (см. INTEGRATION_INSTRUCTIONS.md): corrected_modules/* скопированы
# поверх Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_
# REGISTRY. Ожидаемое расположение поставки в репозитории:
#   Samsung_V4_STAGE_H2_1_1/SAMSUNG_V4_STAGE_H2_1_1_FINAL_CORRECTIONS/
#
# FAIL-CLOSED ГЕЙТЫ ИНТЕГРАЦИИ (два уровня):
#   Гейт 1 (исправления H.2.1): validators/immutability.py присутствует
#     И вложенная мутация Definition (entry_logic.mandatory[0]) блокируется.
#   Гейт 2 (исправление H.2.1.1, ТЗ §6): blocks, переданный прямому
#     конструктору КАК ОБЫЧНЫЙ СПИСОК, обязан быть нормализован в tuple —
#     попытка append обязана быть отклонена. На неисправленном модуле
#     H.2.1 append проходил молча — сборка падает с явной инструкцией.
#
# Таким образом «тихого» прогона против старой версии модуля быть не
# может: тесты H.2.1.1 физически не выполняются на неисправленном коде.
#
# Окружение: корень H.2 добавляется в sys.path (первым); НИКАКИХ чтений
# окружения, сети и внешних путей. Мост Stage A находит принятый
# candidate/strategy_api.py детерминированным поиском предков (как в H.2).

import copy
import json
import os
import sys

import pytest

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_H211_ROOT = os.path.dirname(_THIS_DIR)

H2_ROOT = None
_current = _H211_ROOT
for _ in range(8):
    _candidate = os.path.join(
        _current, "Samsung_V4_STAGE_H2",
        "SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY")
    if os.path.isfile(os.path.join(_candidate, "validators",
                                   "canonical.py")):
        H2_ROOT = _candidate
        break
    _parent = os.path.dirname(_current)
    if _parent == _current:
        break
    _current = _parent

if H2_ROOT is None:
    raise pytest.UsageError(
        "H.2.1.1: не найдена интегрированная папка H.2 "
        "(Samsung_V4_STAGE_H2/SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_"
        "REGISTRY с validators/canonical.py). Поместите папку H.2.1.1 "
        "(Samsung_V4_STAGE_H2_1_1/SAMSUNG_V4_STAGE_H2_1_1_FINAL_"
        "CORRECTIONS) рядом с Samsung_V4_STAGE_H2 в корне репозитория "
        "и выполните INTEGRATION_INSTRUCTIONS.md.")

# --- ГЕЙТ 1: исправления H.2.1 присутствуют (fail-closed) -------------------

if not os.path.isfile(os.path.join(H2_ROOT, "validators",
                                   "immutability.py")):
    raise pytest.UsageError(
        "H.2.1.1: validators/immutability.py отсутствует в папке H.2 — "
        "исправления H.2.1 не интегрированы. Выполните шаги 1-2 из "
        "INTEGRATION_INSTRUCTIONS.md, затем повторите запуск тестов.")

if H2_ROOT not in sys.path:
    sys.path.insert(0, H2_ROOT)

from strategy_definitions import DefinitionDocument  # noqa: E402
from strategy_definitions.model import BlockInstance, BlockRole  # noqa: E402


def _h21_integration_gate() -> None:
    """Гейт 1: вложенная мутация обязана быть отклонена (исправление
    H.2.1). На неисправленном H.2 проходила бы молча."""
    document = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
    try:
        document.entry_logic["mandatory"][0]["condition_id"] = "gate_x"
    except Exception:
        return
    raise pytest.UsageError(
        "H.2.1.1: вложенная мутация Definition ПРОШЛА — исправления "
        "H.2.1 не интегрированы (validators/immutability.py + "
        "strategy_definitions/model.py). Тесты отключены (fail-closed).")


def _h211_blocks_gate() -> None:
    """Гейт 2 (ТЗ H.2.1.1 §6): blocks как обычный список в прямом
    конструкторе обязан нормализоваться в неизменяемый tuple — append
    обязан быть отклонен. На модуле H.2.1 (без исправления H.2.1.1)
    append проходил молча, документ оставался изменяемым."""
    source = [BlockInstance(instance_id="trend_filter",
                            block_id="adx_regime",
                            block_version="1.0.0",
                            role=BlockRole.ENTRY_FILTER)]
    document = DefinitionDocument(
        schema_version="strategy_definition_v1",
        strategy_id="user_trend_example",
        strategy_version="1.0.0",
        family="trend_following",
        name="gate", description="integration gate",
        blocks=source,
    )
    try:
        document.blocks.append(
            BlockInstance(instance_id="ghost", block_id="macd",
                          block_version="1.0.0",
                          role=BlockRole.ENTRY_CONFIRMATION))
    except Exception:
        return
    raise pytest.UsageError(
        "H.2.1.1: мутация blocks ПРОШЛА (append по списку внутри "
        "«неизменяемого» DefinitionDocument) — ИСПРАВЛЕННЫЙ МОДУЛЬ НЕ "
        "УСТАНОВЛЕН. Тесты выполнялись бы против старой версии "
        "strategy_definitions/model.py (H.2.1). Скопируйте "
        "corrected_modules/strategy_definitions/model.py из поставки "
        "H.2.1.1 в папку H.2 (шаг 2 INTEGRATION_INSTRUCTIONS.md) и "
        "повторите запуск. Тесты отключены (fail-closed).")


# --- Канонические fixture-данные (копия H.2 tests/conftest.py) --------------

CANONICAL_DEFINITION = {
    "schema_version": "strategy_definition_v1",
    "strategy_id": "user_trend_example",
    "strategy_version": "1.0.0",
    "family": "trend_following",
    "name": "User Trend Example",
    "description": "Архитектурный fixture Stage H.2 (тестовое определение)",
    "blocks": [
        {"instance_id": "trend_filter", "block_id": "adx_regime",
         "block_version": "1.0.0", "role": "entry_filter"},
        {"instance_id": "momentum", "block_id": "macd",
         "block_version": "1.0.0", "role": "entry_confirmation"},
        {"instance_id": "vol_filter", "block_id": "relative_volume",
         "block_version": "1.0.0", "role": "entry_filter"},
        {"instance_id": "exit_stop", "block_id": "initial_stop",
         "block_version": "1.0.0", "role": "exit_rule"},
        {"instance_id": "risk_budget", "block_id": "risk_per_trade",
         "block_version": "1.0.0", "role": "risk_declaration"},
    ],
    "parameters": [
        {"name": "entry_histogram_min", "param_type": "float",
         "minimum": 0.0, "required": True,
         "description": "Минимум гистограммы MACD (значение в профиле)"},
    ],
    "entry_logic": {
        "mandatory": [
            {"condition_id": "c_trend_mode", "instance_id": "trend_filter",
             "operator": "is_true"},
            {"condition_id": "c_momentum_up", "instance_id": "momentum",
             "operator": "gt", "operand_param": "entry_histogram_min"},
        ],
        "veto": [
            {"condition_id": "c_momentum_down", "instance_id": "momentum",
             "operator": "is_false"},
        ],
    },
    "exit_logic": {
        "rules": [{"rule_id": "r_initial_stop", "instance_id": "exit_stop",
                   "priority": 10}],
    },
    "constraints": {"long_only": True, "requires_calendar": False},
    "data_requirements": {"min_history_candles": 120},
}


def make_direct_definition_blocks(source_blocks):
    """DefinitionDocument, собранный ПРЯМЫМ конструктором (минуя
    from_mapping) из готовых BlockInstance — путь, который проверяет
    ТЗ H.2.1.1 §2. Остальные поля соответствуют каноническому fixture."""
    return DefinitionDocument(
        schema_version=CANONICAL_DEFINITION["schema_version"],
        strategy_id=CANONICAL_DEFINITION["strategy_id"],
        strategy_version=CANONICAL_DEFINITION["strategy_version"],
        family=CANONICAL_DEFINITION["family"],
        name=CANONICAL_DEFINITION["name"],
        description=CANONICAL_DEFINITION["description"],
        blocks=source_blocks,
        parameters=[dict(spec)
                    for spec in CANONICAL_DEFINITION["parameters"]],
        entry_logic=copy.deepcopy(CANONICAL_DEFINITION["entry_logic"]),
        exit_logic=copy.deepcopy(CANONICAL_DEFINITION["exit_logic"]),
        constraints=dict(CANONICAL_DEFINITION["constraints"]),
        data_requirements=dict(CANONICAL_DEFINITION["data_requirements"]),
    )


def canonical_blocks(document):
    """Наблюдаемое состояние blocks: список сериализованных экземпляров
    (стабильный JSON-вид, независимый от внутренних типов)."""
    return json.dumps([block.as_dict() for block in document.blocks],
                      sort_keys=True, ensure_ascii=False)


def full_state(document):
    """Полное наблюдаемое состояние документа (стабильный JSON-вид)."""
    return json.dumps(document.as_dict(), sort_keys=True,
                      ensure_ascii=False)


# --- fixtures ----------------------------------------------------------------

_h21_integration_gate()
_h211_blocks_gate()


@pytest.fixture()
def definition():
    """Канонический fixture-definition (штатный путь from_mapping)."""
    return DefinitionDocument.from_mapping(CANONICAL_DEFINITION)


@pytest.fixture()
def valid_blocks():
    """Валидные BlockInstance, эквивалентные blocks канонического fixture
    (в том же порядке — для сравнения путей создания)."""
    return [BlockInstance(instance_id=raw["instance_id"],
                          block_id=raw["block_id"],
                          block_version=raw["block_version"],
                          role=BlockRole(raw["role"]))
            for raw in CANONICAL_DEFINITION["blocks"]]

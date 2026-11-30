# tests/conftest.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# Фикстурная база тестов Strategy Runtime.
#
# ОКРУЖЕНИЕ: корень ИНТЕГРИРОВАННОЙ базы H.2
# (Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED с исправлениями H.2.1 и
# H.2.1.1) добавляется в sys.path ПЕРВЫМ; H.3 не дублирует контракты
# H.2, а использует их напрямую. Ожидаемая раскладка репозитория:
#
#   <корень репозитория>/
#   ├── Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED/   # принятая база (4df57c1b…)
#   ├── candidate/                                 # принятый Stage A
#   └── Samsung_V4_STAGE_H3/
#       └── SAMSUNG_V4_STAGE_H3_STRATEGY_RUNTIME/  # поставка H.3
#
# FAIL-CLOSED ГЕЙТ МОДУЛЯ: тесты H.3 обязаны выполняться против
# ИНТЕГРИРОВАННОЙ базы H.2 с исправлениями H.2.1/H.2.1.1. Проверяется:
#   (1) validators/immutability.py присутствует (исправление H.2.1);
#   (2) импортированный strategy_definitions/model.py ФИЗИЧЕСКИ лежит
#       в найденной папке базы И его SHA-256 равен принятому якорю
#       интеграции H.2.1.1 — «тихого» прогона против посторонней
#       копии быть не может.
#
# НИКАКИХ чтений окружения, сети и внешних путей; все fixture-данные
# детерминированы (фиксированные метки времени, последовательный
# генератор runtime_instance_id).

import hashlib
import json
import os
import sys

import pytest

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_H3_ROOT = os.path.dirname(_THIS_DIR)

# Принятый якорь интеграции: SHA-256 strategy_definitions/model.py в
# составе Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED (исправление H.2.1.1,
# проверено владельцем при интеграции, commit 4df57c1b).
ACCEPTED_DEFINITIONS_MODEL_SHA256 = (
    "41da257508c9867862f36947e54f93f9d095202a768cd3250cb3222020871090")


def _find_h2_root():
    """Детерминированный поиск интегрированной базы H.2 по предкам."""
    layouts = (
        ("Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED", None),
        ("Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED",
         "SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY"),
        ("Samsung_V4_STAGE_H2",
         "SAMSUNG_V4_STAGE_H2_STRATEGY_PROFILES_AND_REGISTRY"),
    )
    current = _H3_ROOT
    for _ in range(8):
        for top, nested in layouts:
            candidate = os.path.join(current, top)
            if nested is not None:
                candidate = os.path.join(candidate, nested)
            if os.path.isfile(os.path.join(
                    candidate, "strategy_definitions", "model.py")) and \
                    os.path.isfile(os.path.join(
                        candidate, "validators", "canonical.py")):
                return candidate
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None


H2_ROOT = _find_h2_root()

if H2_ROOT is None:
    raise pytest.UsageError(
        "H.3: не найдена интегрированная база H.2 "
        "(Samsung_V4_STAGE_H2_INTEGRATED_VERIFIED с "
        "strategy_definitions/model.py и validators/canonical.py). "
        "Поместите поставку H.3 рядом с базой (см. раскладку в шапке "
        "этого файла) и повторите запуск.")

if not os.path.isfile(os.path.join(H2_ROOT, "validators",
                                   "immutability.py")):
    raise pytest.UsageError(
        "H.3: validators/immutability.py отсутствует в базе H.2 — "
        "исправления H.2.1 не интегрированы; тесты H.3 отключены "
        "(fail-closed).")

if H2_ROOT not in sys.path:
    sys.path.insert(0, H2_ROOT)
if _H3_ROOT not in sys.path:
    sys.path.insert(0, _H3_ROOT)

from strategy_definitions import DefinitionDocument  # noqa: E402
from strategy_definitions.model import BlockRole  # noqa: E402
from parameter_profiles import ParameterProfile  # noqa: E402
from parameter_profiles.validate import validate_profile  # noqa: E402
from strategy_passports.builder import build_passport  # noqa: E402
from block_registry import (  # noqa: E402
    BlockRegistry,
    load_catalog_document,
    load_catalog_into_registry,
    register_initial_catalog,
)

import strategy_runtime  # noqa: E402
from strategy_runtime import (  # noqa: E402
    ExecutiveBlockRegistry,
    LifecycleStatus,
    RuntimeEventType,
    RuntimeManager,
    SequentialIdGenerator,
    make_event,
)
from runtime_test_blocks import RUNTIME_TEST_EXECUTORS  # noqa: E402

# --- ГЕЙТ: тесты выполняются против интегрированной базы H.2.1.1 ----------

_definitions_model_file = \
    sys.modules["strategy_definitions.model"].__file__
_definitions_model_resolved = os.path.realpath(_definitions_model_file)
_h2_root_resolved = os.path.realpath(H2_ROOT)
if os.path.dirname(_definitions_model_resolved) != \
        os.path.realpath(os.path.join(_h2_root_resolved,
                                      "strategy_definitions")):
    raise pytest.UsageError(
        "H.3: импортированный strategy_definitions.model лежит ВНЕ "
        f"интегрированной базы ({_definitions_model_resolved} не в "
        f"{_h2_root_resolved}) — тесты выполнялись бы против "
        "посторонней копии контрактов (fail-closed).")
with open(_definitions_model_file, "rb") as _handle:
    _model_sha = hashlib.sha256(_handle.read()).hexdigest()
if _model_sha != ACCEPTED_DEFINITIONS_MODEL_SHA256:
    raise pytest.UsageError(
        "H.3: SHA-256 strategy_definitions/model.py "
        f"({_model_sha}) не равен принятому якорю интеграции H.2.1.1 "
        f"({ACCEPTED_DEFINITIONS_MODEL_SHA256}) — база не содержит "
        "исправления blocks-immutability; тесты отключены "
        "(fail-closed).")

# --- Канонические fixture-данные H.3 (общий модуль) ---------------------------

from h3_test_fixtures import (  # noqa: E402
    CANONICAL_DEFINITION_H2,
    RUNTIME_FIXTURE_CATALOG,
    RUNTIME_FIXTURE_CATALOG_PATH,
    RUNTIME_TEST_DEFINITION,
    RUNTIME_TEST_PARAMS,
    make_profile_mapping,
)

# --- fixtures ----------------------------------------------------------------

@pytest.fixture()
def specification_registry():
    """Реестр спецификаций: 31 SPECIFIED блок + fixture-каталог H.3."""
    registry = BlockRegistry(allow_fixtures=True)
    register_initial_catalog(registry)
    document = load_catalog_document(RUNTIME_FIXTURE_CATALOG)
    load_catalog_into_registry(document, registry)
    return registry


@pytest.fixture()
def executive_registry(specification_registry):
    """Executive Block Registry с тремя техническими реализациями."""
    registry = ExecutiveBlockRegistry()
    for executor in RUNTIME_TEST_EXECUTORS:
        registry.register(executor,
                          specification_registry=specification_registry)
    return registry


@pytest.fixture()
def definition():
    return DefinitionDocument.from_mapping(RUNTIME_TEST_DEFINITION)


@pytest.fixture()
def validated_profile(specification_registry, definition):
    profile = ParameterProfile.from_mapping(make_profile_mapping())
    return validate_profile(profile, definition, specification_registry)


@pytest.fixture()
def profile(validated_profile):
    return validated_profile.profile


@pytest.fixture()
def passport(specification_registry, definition):
    return build_passport(definition, specification_registry)


@pytest.fixture()
def manager():
    """Manager с детерминированным генератором идентификаторов."""
    return RuntimeManager(id_generator=SequentialIdGenerator())


@pytest.fixture()
def active_instance(manager, definition, profile, passport,
                    specification_registry, executive_registry):
    """Созданный -> инициализированный -> активный экземпляр."""
    instance = manager.create_instance(
        definition=definition,
        profile=profile,
        passport=passport,
        specification_registry=specification_registry,
        executive_registry=executive_registry,
        instrument_id="sber",
        execution_run_id="run_a",
    )
    instance.initialize()
    instance.start()
    return instance

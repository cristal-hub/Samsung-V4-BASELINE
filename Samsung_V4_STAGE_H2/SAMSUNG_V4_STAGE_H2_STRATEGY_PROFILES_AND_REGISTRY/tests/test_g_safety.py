# tests/test_g_safety.py
# SAMSUNG V4 — STAGE H.2. Группа G: Security / safety tests (ТЗ §12.G).
#   отсутствие сетевых вызовов; отсутствие брокерских вызовов;
#   отсутствие отправки ордеров; запрет произвольного выполнения кода
#   из Definition; отсутствие чтения секретов и .env.
#
# Методика: статический AST-скан ВСЕХ исходников слоёв H.2 + поведен-
# ческие проверки. Сканируются: validators/, compat/, block_registry/,
# strategy_definitions/, parameter_profiles/, strategy_passports/,
# active_selection/ (tests/ и docs не являются исполняемым слоем).

import ast
import os

import pytest

H2_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCAN_DIRS = (
    "validators", "compat", "block_registry", "strategy_definitions",
    "parameter_profiles", "strategy_passports", "active_selection",
)

FORBIDDEN_MODULES = {
    # сеть
    "socket", "ssl", "http", "urllib", "urllib.request", "urllib.parse",
    "http.client", "ftplib", "telnetlib", "smtplib", "asyncio",
    "requests", "aiohttp", "websocket", "websockets", "grpc",
    # процессы/система
    "subprocess", "multiprocessing", "ctypes", "pty",
    # брокер SDK / инфраструктура baseline
    "tinkoff", "tinkoff_client", "broker", "brokers",
    # сериализации с риском исполнения кода
    "pickle", "shelve", "dill", "marshal", "yaml",
}

FORBIDDEN_CALL_NAMES = {"eval", "exec", "compile", "__import__",
                        "system", "popen", "getenv"}

FORBIDDEN_TOKENS = ("FORCE_TRADE",)


def iter_package_files():
    for scan_dir in SCAN_DIRS:
        package_dir = os.path.join(H2_ROOT, scan_dir)
        for dirpath, dirnames, filenames in os.walk(package_dir):
            dirnames[:] = [d for d in dirnames
                           if d not in ("__pycache__",)]
            for filename in sorted(filenames):
                if filename.endswith(".py"):
                    yield os.path.join(dirpath, filename)


def parse_file(path):
    with open(path, "r", encoding="utf-8") as handle:
        return ast.parse(handle.read(), filename=path)


def module_name_of(node):
    if isinstance(node, ast.Import):
        for alias in node.names:
            yield alias.name
    elif isinstance(node, ast.ImportFrom):
        if node.module and node.level == 0:
            yield node.module


def _all_import_sources():
    """{(file, module)}: все абсолютные импорты слоёв H.2."""
    result = []
    for path in iter_package_files():
        tree = parse_file(path)
        for node in ast.walk(tree):
            for module in module_name_of(node):
                result.append((path, module))
    return result


def test_no_network_broker_process_modules():
    """ТЗ §12.G: никаких сетевых, брокерских, процессовых импортов."""
    violations = []
    for path, module in _all_import_sources():
        root_module = module.split(".")[0]
        if module in FORBIDDEN_MODULES or root_module in FORBIDDEN_MODULES:
            violations.append(f"{os.path.relpath(path, H2_ROOT)}: {module}")
    assert not violations, \
        f"запрещённые импорты обнаружены: {violations}"


def test_no_env_reads():
    """Никаких чтений os.environ / getenv (скрытые зависимости от
    окружения запрещены ТЗ §2)."""
    violations = []
    for path in iter_package_files():
        tree = parse_file(path)
        for node in ast.walk(tree):
            # os.environ[...] / os.environ.get(...)
            if isinstance(node, ast.Attribute) and \
                    node.attr == "environ":
                violations.append(
                    f"{os.path.relpath(path, H2_ROOT)}: environ")
            if isinstance(node, ast.Call):
                func = node.func
                name = None
                if isinstance(func, ast.Name):
                    name = func.id
                elif isinstance(func, ast.Attribute):
                    name = func.attr
                if name == "getenv":
                    violations.append(
                        f"{os.path.relpath(path, H2_ROOT)}: getenv")
    assert not violations, f"чтение окружения: {violations}"


def test_no_arbitrary_code_execution():
    """ТЗ §12.G: запрет произвольного выполнения кода из Definition.

    В слоях H.2 отсутствуют вызовы eval/exec/compile/__import__.
    Загрузка принятого strategy_api.py выполняется через
    importlib.util.spec_from_file_location ПО ПУТИ С ПРОВЕРЕННЫМ
    SHA-256 (compat.stage_a_bridge) — это иная операция, явно
    документированная в STAGE_A_PUBLIC_API_COMPATIBILITY.md.
    """
    violations = []
    for path in iter_package_files():
        rel = os.path.relpath(path, H2_ROOT)
        tree = parse_file(path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and \
                        func.id in FORBIDDEN_CALL_NAMES:
                    violations.append(f"{rel}: {func.id}()")
                elif isinstance(func, ast.Attribute) and \
                        func.attr in ("system", "popen"):
                    violations.append(f"{rel}: .{func.attr}()")
            elif isinstance(node, ast.Attribute) and \
                    node.attr == "__globals__":
                violations.append(f"{rel}: __globals__")
    assert not violations, f"исполнение кода: {violations}"


def test_datetime_now_only_in_metadata_function():
    """Системное время допустимо ТОЛЬКО в active_selection.log.
    now_utc_iso() (метаданные записи); в валидации и хешировании
    идентичности времени нет (ТЗ §10)."""
    violations = []
    for path in iter_package_files():
        rel = os.path.relpath(path, H2_ROOT)
        if not rel.startswith("active_selection"):
            tree = parse_file(path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and \
                        node.attr in ("now", "utcnow"):
                    violations.append(f"{rel}: datetime.{node.attr}")
    assert not violations, \
        f"системное время вне метаданных: {violations}"
    # разрешённое место существует и используется только для метаданных
    log_source = os.path.join(H2_ROOT, "active_selection", "log.py")
    tree = parse_file(log_source)
    now_uses = [node for node in ast.walk(tree)
                if isinstance(node, ast.Attribute) and node.attr == "now"]
    assert len(now_uses) == 1  # ровно now_utc_iso()


def test_no_forced_trade_tokens():
    """FORCE_TRADE отсутствует во всех слоях H.2 (ТЗ §2)."""
    for path in iter_package_files():
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read()
        for token in FORBIDDEN_TOKENS:
            assert token not in source, \
                f"{os.path.relpath(path, H2_ROOT)} содержит {token}"


def test_file_reads_explicit_only():
    """Чтение файлов — ТОЛЬКО по явно переданным путям: persistence
    (document), bridge (strategy_api), catalog (пакетный ресурс)."""
    allowed = {
        os.path.normpath(os.path.join("validators", "persistence.py")),
        os.path.normpath(os.path.join("compat", "stage_a_bridge.py")),
        os.path.normpath(os.path.join("block_registry", "catalog.py")),
    }
    for path in iter_package_files():
        rel = os.path.normpath(os.path.relpath(path, H2_ROOT))
        tree = parse_file(path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and \
                    isinstance(node.func, ast.Name) and \
                    node.func.id == "open":
                assert rel in allowed, \
                    f"{rel}: прямой open() вне явных точек чтения"


def test_no_secrets_in_definitions():
    """Definition с полями-подозрениями на секреты отклоняется как
    неизвестное поле (fail-closed), а не сохраняется."""
    from strategy_definitions import DefinitionDocument
    from validators.errors import DefinitionError
    from conftest import CANONICAL_DEFINITION
    import copy
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["api_key"] = "SK-FAKE-1234"
    with pytest.raises(DefinitionError, match="неизвестные ключи"):
        DefinitionDocument.from_mapping(mapping)
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["blocks"][0]["token"] = "secret"
    with pytest.raises(DefinitionError, match="неизвестные ключи"):
        DefinitionDocument.from_mapping(mapping)


def test_no_code_strings_executed_from_definitions():
    """Строки из definition никогда не исполняются: даже если их
    содержимое похоже на код, документ лишь валидируется структурно."""
    from strategy_definitions import DefinitionDocument
    from conftest import CANONICAL_DEFINITION
    import copy
    mapping = copy.deepcopy(CANONICAL_DEFINITION)
    mapping["description"] = "__import__('os').system('echo hacked')"
    document = DefinitionDocument.from_mapping(mapping)  # валидно как текст
    assert document.description.startswith("__import__")
    # в sys.modules не появился os/system-эффект: exec отсутствует в
    # слоях H.2 (проверяется AST-тестом test_no_arbitrary_code_execution)


def test_profile_unknown_key_rejected_fail_closed():
    from parameter_profiles import ParameterProfile
    from validators.errors import ProfileError
    from conftest import make_profile_mapping
    mapping = make_profile_mapping()
    mapping["engine_override"] = {"commission_rate": 0.0}
    with pytest.raises(ProfileError, match="неизвестные ключи"):
        ParameterProfile.from_mapping(mapping)


def test_no_h2_changes_to_engine_config_keys(registry, definition):
    """Профили H.2 физически не могут содержать ключей движка/
    риска/исполнения (прецедент USER_STRATEGY_SWITCHING_DESIGN.md §2):
    Union-набор параметров fixture-стратегии их не содержит, а
    произвольная подстановка отклоняется Stage A (неизвестный ключ)."""
    from parameter_profiles import ParameterProfile
    from parameter_profiles.validate import validate_profile
    from validators.errors import ProfileError
    from conftest import make_profile_mapping
    # ключи движка отсутствуют в union-наборе fixture-стратегии
    from strategy_definitions.validate import collect_param_universe
    universe = collect_param_universe(definition, registry)
    for forbidden in ("commission_rate", "stop_loss_fraction",
                      "take_profit_fraction", "USE_SANDBOX", "PROFILE",
                      "ACTIVE_STRATEGY"):
        assert forbidden not in universe
        mapping = make_profile_mapping()
        mapping["params"][forbidden] = 1
        mapping["param_spec_bindings"].append({
            "param_name": forbidden,
            "source": {"kind": "definition"}})
        with pytest.raises(ProfileError):
            profile = ParameterProfile.from_mapping(mapping)
            validate_profile(profile, definition, registry)

# tests/test_h_safety.py
# SAMSUNG V4 — STAGE H.3. Безопасность и fail-closed (ТЗ H.3 §10, §14, §15).
#
# Проверяются РЕАЛЬНЫЕ свойства:
#   * fail-closed: нарушение целостности состояния переводит экземпляр
#     в FAILED; продолжение исполнения невозможно;
#   * каждая контролируемая ошибка НЕ меняет состояние (нет частичных
#     изменений);
#   * запрет торговых действий: нет ордеров, брокера, сети, LIVE;
#   * FORCE_TRADE не используется и не упоминается (наследие запрета
#     H.2.1.1 сохраняется);
#   * реестр событий/ошибок соответствует обязательному минимуму ТЗ §10.

import ast
import json
import os

import pytest

from strategy_runtime import (
    ExecutionRunMismatch,
    InvalidEvent,
    InvalidLifecycleTransition,
    LifecycleStatus,
    RuntimeEventType,
    StateIntegrityError,
)

from tests_helpers import BAR_1, canonical_event

_H3_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# --- fail-closed при нарушении целостности состояния ---------------------------

def test_integrity_violation_transitions_to_failed(
        active_instance, monkeypatch):
    """StateIntegrityError при фиксации -> экземпляр FAILED, состояние
    сохранено, продолжение запрещено."""
    from strategy_runtime import state as state_module

    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    sha_before = instance.state_sha256()

    original = state_module.RuntimeState.integrity_check
    calls = {"n": 0}

    def failing_check(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise StateIntegrityError(
                "симулированное нарушение инвариантов состояния")
        return original(*args, **kwargs)

    monkeypatch.setattr(state_module.RuntimeState, "integrity_check",
                        failing_check)
    with pytest.raises(StateIntegrityError):
        instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}))
    assert instance.lifecycle_status is LifecycleStatus.FAILED
    assert instance.state_sha256() == sha_before  # состояние сохранено
    with pytest.raises(InvalidLifecycleTransition):
        instance.process_event(canonical_event(3, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 102.0}))
    monkeypatch.undo()
    # Восстановление только через reset (явная операция владельца);
    # после reset поток сменён (epoch 2) — события доставляются в нём.
    instance.reset()
    instance.initialize()
    instance.start()
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE,
                                           {"price": 100.0}, stream_epoch=2))
    assert instance.state_payload()["events_processed"] == 1


def test_every_controlled_error_leaves_state_unchanged(active_instance):
    """Матрица fail-closed: после каждой контролируемой ошибки состояние
    экземпляра побитово равно состоянию до ошибки."""
    from strategy_runtime import (
        DuplicateEvent,
        ExecutionRunMismatch,
        InstrumentMismatch,
        OutOfOrderEvent,
    )
    instance = active_instance
    instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    baseline = (instance.state_version, instance.state_sha256(),
                instance.lifecycle_status.value)
    error_events = [
        (DuplicateEvent, canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 101.0}, event_id="evt-0001")),
        (OutOfOrderEvent, canonical_event(4, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 102.0})),
        (OutOfOrderEvent, canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 103.0}, event_id="evt-late", event_time="2026-01-02T09:00:00Z")),
        (InstrumentMismatch, canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 104.0}, instrument_id="gazp")),
        (ExecutionRunMismatch, canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 105.0}, execution_run_id="run_b", event_id="evt-other-run")),
        (InvalidEvent, canonical_event(2, RuntimeEventType.SESSION_ENDED, {})),
    ]
    for expected_error, event in error_events:
        with pytest.raises(expected_error):
            instance.process_event(event)
        assert (instance.state_version, instance.state_sha256(),
                instance.lifecycle_status.value) == baseline
    # Обработка в PAUSED — контролируемый отказ без изменения состояния.
    instance.pause()
    with pytest.raises(InvalidLifecycleTransition):
        instance.process_event(canonical_event(2, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 106.0}))
    assert instance.state_sha256() == baseline[1]
    instance.resume()
    assert (instance.state_version, instance.state_sha256(),
            instance.lifecycle_status.value) == baseline


# --- запрет торговых действий и запрещённого scope ------------------------------

FORBIDDEN_MODULES = {
    "socket", "ssl", "urllib", "http", "ftplib", "smtplib", "poplib",
    "imaplib", "telnetlib", "xmlrpc", "subprocess", "ctypes",
    "multiprocessing", "threading", "asyncio", "requests", "websocket",
    "pandas", "numpy",
}
FORBIDDEN_CALLS = {"open", "eval", "exec", "compile", "__import__",
                   "system", "popen", "remove", "unlink", "rename"}


def _runtime_sources():
    for package in ("strategy_runtime", "runtime_test_blocks"):
        package_dir = os.path.join(_H3_ROOT, package)
        for name in sorted(os.listdir(package_dir)):
            if name.endswith(".py"):
                path = os.path.join(package_dir, name)
                with open(path, "r", encoding="utf-8") as handle:
                    yield package, name, path, handle.read()


def test_no_network_broker_or_process_imports():
    """Модули Runtime не импортируют сеть/процессы/потоки/брокера."""
    checked = 0
    for package, name, path, source in _runtime_sources():
        tree = ast.parse(source, filename=path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in FORBIDDEN_MODULES, \
                        f"{package}/{name}: запрещённый import {alias.name}"
                    checked += 1
            elif isinstance(node, ast.ImportFrom):
                top = (node.module or "").split(".")[0]
                if node.level == 0 and top:
                    assert top not in FORBIDDEN_MODULES, \
                        f"{package}/{name}: запрещённый import from {node.module}"
                    checked += 1
    assert checked > 30  # проверка реально выполняется


def test_no_file_io_eval_or_process_calls_in_runtime():
    """Runtime не выполняет файловых операций и динамического кода
    (единственный файловый канал — persistence-адаптер, который
    делегирует принятому validators.persistence H.2)."""
    forbidden_attribute_calls = {"system", "popen", "unlink", "rename",
                                 "rmtree"}
    for package, name, path, source in _runtime_sources():
        tree = ast.parse(source, filename=path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and \
                    isinstance(node.func, ast.Name):
                assert node.func.id not in FORBIDDEN_CALLS, \
                    f"{package}/{name}: вызов {node.func.id}() запрещён"
            if isinstance(node, ast.Call) and \
                    isinstance(node.func, ast.Attribute):
                assert node.func.attr not in forbidden_attribute_calls, \
                    f"{package}/{name}: вызов .{node.func.attr}() запрещён"


def test_force_trade_absent_from_sources_and_symbols():
    """FORCE_TRADE не используется и не упоминается (ТЗ H.3 §14)."""
    for package, name, path, source in _runtime_sources():
        assert "FORCE_TRADE" not in source, \
            f"{package}/{name}: упоминание FORCE_TRADE запрещено"
    import strategy_runtime
    import runtime_test_blocks
    for module in (strategy_runtime, runtime_test_blocks):
        for attr in dir(module):
            assert "FORCE_TRADE" not in attr.upper()


def test_no_order_execution_symbols_in_runtime_api():
    """Публичный API Runtime не содержит исполнителей ордеров:
    Runtime выдаёт нормализованные результаты обработки событий,
    а не торговые действия."""
    import strategy_runtime
    forbidden_fragments = ("place_order", "submit_order", "send_order",
                           "create_order", "cancel_order", "execute_order")
    public_api = [name for name in dir(strategy_runtime)
                  if not name.startswith("_")]
    for name in public_api:
        lowered = name.lower()
        for fragment in forbidden_fragments:
            assert fragment not in lowered, \
                f"публичный символ {name} содержит {fragment}"


def test_error_surface_matches_contract():
    """Обязательный минимум ошибок ТЗ H.3 §10 присутствует целиком;
    сверх минимума добавлены контролируемые ошибки расширений H.3
    (ExecutiveBlockRegistrationError, ExecutionRunMismatch)."""
    from strategy_runtime import errors
    required = [
        "InvalidRuntimeIdentity",
        "InvalidLifecycleTransition",
        "InvalidEvent",
        "DuplicateEvent",
        "OutOfOrderEvent",
        "InstrumentMismatch",
        "UnsupportedBlock",
        "BlockExecutionError",
        "StateIntegrityError",
        "StateVersionMismatch",
        "DefinitionProfileMismatch",
        "PassportValidationError",
    ]
    for name in required:
        cls = getattr(errors, name, None)
        assert cls is not None, f"отсутствует ошибка {name}"
        assert issubclass(cls, errors.StrategyRuntimeError)
    # Расширения H.3 (не заменяют обязательный минимум).
    for name in ("ExecutiveBlockRegistrationError", "ExecutionRunMismatch"):
        cls = getattr(errors, name, None)
        assert cls is not None, f"отсутствует ошибка расширения {name}"
        assert issubclass(cls, errors.StrategyRuntimeError)


def test_no_trading_statuses_in_lifecycle():
    """Модель жизненного цикла не содержит торговых статусов/состояний
    позиции (позиция — вне скоупа H.3)."""
    from strategy_runtime import LifecycleStatus
    allowed = {"CREATED", "INITIALIZED", "ACTIVE", "PAUSED", "COMPLETED",
               "FAILED", "RESET"}
    assert {status.value for status in LifecycleStatus} == allowed


def test_block_outputs_are_pure_data(active_instance):
    """Результаты блоков — нормализованные данные (JSON-совместимые),
    а не ордера/инструкции исполнения."""
    active_instance.process_event(canonical_event(1, RuntimeEventType.MARKET_DATA_UPDATE, {"price": 100.0}))
    result = active_instance.process_event(canonical_event(2, RuntimeEventType.BAR_CLOSED, {"bar": BAR_1}))
    flat = json.dumps(jsonable_local(dict(result.block_outputs)),
                      sort_keys=True)
    for token in ("order", "fill", "broker", "live"):
        assert token not in flat
    # Проверка чисел/значений: только числа и None.
    for instance_outputs in result.block_outputs.values():
        for value in instance_outputs.values():
            assert value is None or isinstance(value, (int, float, str, bool))


from validators.immutability import jsonable_copy as jsonable_local

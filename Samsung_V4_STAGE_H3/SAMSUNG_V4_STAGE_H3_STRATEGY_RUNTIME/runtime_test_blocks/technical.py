# runtime_test_blocks/technical.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# Технические тестовые блоки Runtime (нейтральные, без торговой логики).
#
# НАЗНАЧЕНИЕ (ТЗ H.3 §8): минимальный набор ТЕХНИЧЕСКИХ блоков,
# исключительно для доказательства работы Runtime (регистрация,
# совместимость со спецификацией, изолированное состояние, детерминизм).
# Это НЕ торговая стратегия и НЕ прибыльная модель:
#   * test_const_output     — постоянный результат (stateless);
#   * test_linear_counter   — простой детерминированный счётчик событий
#                             (stateful);
#   * test_last_price_delta — арифметическая дельта последней
#                             нормализованной цены (stateful).
# Ни один из блоков не принимает торговых решений, не обращается к
# ордерам/брокеру/сети и не использует системное время: результат —
# чистая функция входа и (для stateful) собственного изолированного
# состояния.
#
# КАТАЛОГ: блоки поставляются как FIXTURE-записи отдельного каталога
# (data/runtime_test_fixture_catalog_v1.json, catalog_kind=test_fixtures)
# и принимаются реестром спецификаций H.2 ТОЛЬКО с allow_fixtures=True
# (тестовые каталоги не смешиваются с рабочими — прецедент H.2).
# Начальный каталог 31 блока (SPECIFIED ONLY) остаётся без изменений.
#
# БЕЗОПАСНОСТЬ: только stdlib; никаких сетевых/файловых/брокерских
# операций; никакого чтения окружения.

from __future__ import annotations

from typing import Any, Mapping

from strategy_runtime.blocks import (
    BlockExecutionContext,
    BlockExecutionResult,
    BlockExecutor,
)


# --- test_const_output ----------------------------------------------------------

def _const_execute(context: BlockExecutionContext) -> BlockExecutionResult:
    """Постоянный результат: value из профиля параметров (stateless)."""
    value = float(context.params["value"])
    return BlockExecutionResult(
        outputs={"value": value},
        next_state=None,
    )


CONST_OUTPUT_EXECUTOR = BlockExecutor(
    block_id="test_const_output",
    block_version="1.0.0",
    outputs=("value",),
    param_names=("value",),
    stateful=False,
    execute=_const_execute,
    description=("Технический тестовый блок Runtime: возвращает "
                 "постоянное значение из профиля параметров. Не является "
                 "торговой логикой."),
)


# --- test_linear_counter ----------------------------------------------------------

def _counter_execute(context: BlockExecutionContext) -> BlockExecutionResult:
    """Детерминированный счётчик: value = slope * count + intercept.

    count — число событий, обработанных ЭТИМ экземпляром Runtime
    (состояние блока изолировано по экземпляру); каждый обработанный
    event увеличивает счётчик ровно на 1.
    """
    state = dict(context.state)
    count = int(state.get("count", 0))
    slope = float(context.params["slope"])
    intercept = float(context.params["intercept"])
    next_count = count + 1
    return BlockExecutionResult(
        outputs={
            "count": next_count,
            "linear_value": slope * next_count + intercept,
        },
        next_state={"count": next_count},
    )


def _counter_initial_state() -> Mapping[str, Any]:
    return {"count": 0}


LINEAR_COUNTER_EXECUTOR = BlockExecutor(
    block_id="test_linear_counter",
    block_version="1.0.0",
    outputs=("count", "linear_value"),
    param_names=("slope", "intercept"),
    stateful=True,
    execute=_counter_execute,
    initial_state=_counter_initial_state,
    description=("Технический тестовый stateful блок Runtime: счётчик "
                 "обработанных событий с линейной функцией результата. "
                 "Не является торговой логикой."),
)


# --- test_last_price_delta ----------------------------------------------------------

def _delta_execute(context: BlockExecutionContext) -> BlockExecutionResult:
    """Арифметическая дельта цены (stateful).

    MARKET_DATA_UPDATE: delta = (price - last_price) * scale; первая
    цена (last_price отсутствует) даёт delta = None и запоминается.
    BAR_CLOSED: дельта считается по close закрытого бара.
    SESSION_STARTED/ENDED: delta = None, last_price не меняется.
    """
    state = dict(context.state)
    scale = float(context.params["scale"])
    last_price = state.get("last_price")
    current_price: float
    touched = False
    if context.event.event_type.value == "MARKET_DATA_UPDATE":
        current_price = float(context.event.payload["price"])
        touched = True
    elif context.event.event_type.value == "BAR_CLOSED":
        current_price = float(context.event.payload["bar"]["close"])
        touched = True
    else:
        current_price = 0.0  # не используется (touched=False)
    if touched and last_price is not None:
        delta = (current_price - float(last_price)) * scale
    else:
        delta = None
    next_state: Mapping[str, Any] = {
        "last_price": current_price if touched else last_price,
        "updates": int(state.get("updates", 0)) + (1 if touched else 0),
    }
    return BlockExecutionResult(
        outputs={"delta": delta},
        next_state=next_state,
    )


def _delta_initial_state() -> Mapping[str, Any]:
    return {"last_price": None, "updates": 0}


LAST_PRICE_DELTA_EXECUTOR = BlockExecutor(
    block_id="test_last_price_delta",
    block_version="1.0.0",
    outputs=("delta",),
    param_names=("scale",),
    stateful=True,
    execute=_delta_execute,
    initial_state=_delta_initial_state,
    description=("Технический тестовый stateful блок Runtime: арифметическая "
                 "дельта последней нормализованной цены. Не является "
                 "торговой логикой."),
)


# --- публичный набор блоков H.3 ---------------------------------------------------

RUNTIME_TEST_EXECUTORS: "tuple[BlockExecutor, ...]" = (
    CONST_OUTPUT_EXECUTOR,
    LINEAR_COUNTER_EXECUTOR,
    LAST_PRICE_DELTA_EXECUTOR,
)

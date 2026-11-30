# tests/tests_helpers.py
# SAMSUNG V4 — STAGE H.3. Общие детерминированные помощники тестов
# (импортируются тестовыми модулями; fixture-база — в conftest.py).

from strategy_runtime import RuntimeEventType, make_event

# Детерминированная временная база (никаких системных часов).
_BASE_TIME_LABELS = {
    1: "2026-01-02T10:00:00Z",
    2: "2026-01-02T10:01:00Z",
    3: "2026-01-02T10:02:00Z",
    4: "2026-01-02T10:03:00Z",
    5: "2026-01-02T10:04:00Z",
    6: "2026-01-02T10:05:00Z",
    7: "2026-01-02T10:06:00Z",
    8: "2026-01-02T10:07:00Z",
    9: "2026-01-02T10:08:00Z",
    10: "2026-01-02T10:09:00Z",
}


def time_for(sequence_number: int) -> str:
    return _BASE_TIME_LABELS[sequence_number]


def canonical_event(sequence_number: int,
                    event_type: RuntimeEventType = None,
                    payload: "dict | None" = None, *,
                    event_id: "str | None" = None,
                    instrument_id: str = "sber",
                    execution_run_id: str = "run_a",
                    stream_epoch: int = 1,
                    source: str = "historical_feed_run_a",
                    event_time: "str | None" = None):
    """Тестовая фабрика события (корректировка H.3.1).

    Событие по умолчанию привязано к прогону run_a и потоку 1 —
    identity дефолтного fixture-экземпляра conftest. События чужого
    прогона/потока передаются ЯВНО (execution_run_id=/stream_epoch=).
    """
    if event_type is None:
        event_type = RuntimeEventType.MARKET_DATA_UPDATE
    if payload is None:
        payload = {"price": 100.0}
    if event_id is None:
        event_id = f"evt-{sequence_number:04d}"
    if event_time is None:
        event_time = time_for(sequence_number)
    return make_event(
        event_id=event_id,
        event_type=event_type,
        instrument_id=instrument_id,
        event_time=event_time,
        sequence_number=sequence_number,
        payload=dict(payload),
        source=source,
        execution_run_id=execution_run_id,
        stream_epoch=stream_epoch,
    )


BAR_1 = {"open": 100.0, "high": 101.0, "low": 99.0,
         "close": 100.5, "volume": 10}
BAR_2 = {"open": 100.5, "high": 102.0, "low": 100.0,
         "close": 100.0, "volume": 12}

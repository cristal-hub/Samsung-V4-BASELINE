# strategy_runtime/lifecycle.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# STRATEGY RUNTIME — явная конечная модель жизненного цикла экземпляра.
#
# МОДЕЛЬ (ТЗ H.3 §5): семь статусов — CREATED, INITIALIZED, ACTIVE,
# PAUSED, COMPLETED, FAILED, RESET. Все переходы ЯВНЫЕ и перечислены в
# единственной таблице LIFECYCLE_TRANSITIONS; любой переход, отсутствующий
# в таблице, отклоняется контролируемой ошибкой InvalidLifecycleTransition
# (неявные переходы запрещены).
#
#   CREATED      --initialize-->  INITIALIZED
#   RESET        --initialize-->  INITIALIZED
#   INITIALIZED  --start------->  ACTIVE
#   ACTIVE       --pause------->  PAUSED
#   PAUSED       --resume------>  ACTIVE
#   ACTIVE       --complete---->  COMPLETED
#   PAUSED       --complete---->  COMPLETED
#   INITIALIZED  --fail-------->  FAILED
#   ACTIVE       --fail-------->  FAILED
#   PAUSED       --fail-------->  FAILED
#   INITIALIZED  --reset------->  RESET
#   ACTIVE       --reset------->  RESET
#   PAUSED       --reset------->  RESET
#   COMPLETED    --reset------->  RESET
#   FAILED       --reset------->  RESET
#
# СЕМАНТИКА СТАТУСА RESET (обоснование модели): RESET — самостоятельный
# статус «сброшен, ожидает повторной инициализации», а не синоним
# INITIALIZED. Он фиксирует в жизненном цикле факт выполненного сброса
# (в том числе сброс COMPLETED/FAILED-экземпляра) и допускает ровно один
# выход — initialize(). Из RESET состояние создаётся ЗАНОВО, а
# state_version продолжается монотонно (+1) — накопленная история
# версий не переписывается.
#
# ПОЛИТИКА ВОССТАНОВЛЕНИЯ SNAPSHOT (корректировка H.3.1, ТЗ H.3 §5/§7):
# восстановление состояния из snapshot-конверта выполняется ТОЛЬКО в
# заранее подготовленный экземпляр (статус RESTORE_TARGET_STATUS =
# INITIALIZED, т.е. CREATED -> initialize()) и ТОЛЬКО из snapshot,
# снятого в статусе из SNAPSHOT_STATUSES_RESTORE_ALLOWED:
#   INITIALIZED — снимок свежего/неактивированного состояния;
#   ACTIVE      — снимок середины исполнения (штатное восстановление:
#                 состояние с курсорами потока; после restore экземпляр
#                 ОСТАЁТСЯ в INITIALIZED, активация — явным start());
#   PAUSED      — приостановленное исполнение (после restore активация
#                 явным start(): INITIALIZED -> ACTIVE — эквивалент
#                 resume; неявного изменения жизненного цикла нет).
# ЗАПРЕЩЕНЫ для восстановления (контролируемый отказ, без изменения
# состояния и статуса экземпляра):
#   FAILED     — терминальный аварийный статус: восстановление его
#                состояния в другой экземпляр позволило бы продолжить
#                исполнение В ОБХОД FAILED — запрещено; состояние
#                FAILED-экземпляра существует только для диагностики на
#                самом FAILED-экземпляре (до явного reset());
#   COMPLETED  — терминальный штатный статус: продолжение исполнения
#                из него — обход завершения;
#   RESET      — снимок сброшенного состояния не содержит накопленного
#                исполнения (событий нет, курсоры пусты) — восстановить
#                нечего, операция бессмысленна и отклоняется;
#   CREATED    — снимок невозможен (состояние ещё не создано);
#                перечислен для полноты, отклоняется.
# Статус экземпляра restore_snapshot НИКОГДА не изменяет (никаких
# неявных переходов): после restore владелец явно вызывает start().
#
# ДЕЙСТВИЯ И СОСТОЯНИЕ ПО ОПЕРАЦИЯМ (см.
# STATE_AND_LIFECYCLE_SPECIFICATION.md):
#   initialize — создание свежего состояния (CREATED: state_version=1;
#                RESET: state_version=prev+1), инициализация блоков;
#                журнал исполнения НЕ очищается (append-only, финальная
#                корректировка H.3.1: из CREATED он пуст по построению,
#                из RESET сохраняется вместе с записью сброса);
#   start/pause/resume — состояние не меняется;
#   complete — состояние не меняется; обработка событий более невозможна;
#   fail     — состояние СОХРАНЯЕТСЯ для диагностики; обработка запрещена;
#   reset    — состояние пересоздаётся, накопленное состояние теряется,
#              state_version += 1; запись о сбросе ДОБАВЛЯЕТСЯ В КОНЕЦ
#              append-only журнала, история ранее успешно обработанных
#              событий сохраняется (финальная корректировка H.3.1).
#
# БЕЗОПАСНОСТЬ: только stdlib; никаких операций ввода-вывода.

from __future__ import annotations

import enum
from typing import Dict, Tuple

from .errors import InvalidLifecycleTransition


class LifecycleStatus(str, enum.Enum):
    """Статусы жизненного цикла Runtime Instance (ТЗ H.3 §5)."""

    CREATED = "CREATED"
    INITIALIZED = "INITIALIZED"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    RESET = "RESET"


# Явные операции жизненного цикла.
OP_INITIALIZE = "initialize"
OP_START = "start"
OP_PAUSE = "pause"
OP_RESUME = "resume"
OP_COMPLETE = "complete"
OP_FAIL = "fail"
OP_RESET = "reset"

# Единственная таблица переходов: {(статус, операция) -> целевой статус}.
LIFECYCLE_TRANSITIONS: "Dict[Tuple[LifecycleStatus, str], LifecycleStatus]" = {
    (LifecycleStatus.CREATED, OP_INITIALIZE): LifecycleStatus.INITIALIZED,
    (LifecycleStatus.RESET, OP_INITIALIZE): LifecycleStatus.INITIALIZED,
    (LifecycleStatus.INITIALIZED, OP_START): LifecycleStatus.ACTIVE,
    (LifecycleStatus.ACTIVE, OP_PAUSE): LifecycleStatus.PAUSED,
    (LifecycleStatus.PAUSED, OP_RESUME): LifecycleStatus.ACTIVE,
    (LifecycleStatus.ACTIVE, OP_COMPLETE): LifecycleStatus.COMPLETED,
    (LifecycleStatus.PAUSED, OP_COMPLETE): LifecycleStatus.COMPLETED,
    (LifecycleStatus.INITIALIZED, OP_FAIL): LifecycleStatus.FAILED,
    (LifecycleStatus.ACTIVE, OP_FAIL): LifecycleStatus.FAILED,
    (LifecycleStatus.PAUSED, OP_FAIL): LifecycleStatus.FAILED,
    (LifecycleStatus.INITIALIZED, OP_RESET): LifecycleStatus.RESET,
    (LifecycleStatus.ACTIVE, OP_RESET): LifecycleStatus.RESET,
    (LifecycleStatus.PAUSED, OP_RESET): LifecycleStatus.RESET,
    (LifecycleStatus.COMPLETED, OP_RESET): LifecycleStatus.RESET,
    (LifecycleStatus.FAILED, OP_RESET): LifecycleStatus.RESET,
}


def transition(current: LifecycleStatus, operation: str) -> LifecycleStatus:
    """Контролируемый переход; недопустимый — InvalidLifecycleTransition.

    Ошибка содержит текущий статус, запрошенную операцию и перечень
    операций, допустимых в текущем статусе (диагностика владельца).
    """
    if not isinstance(current, LifecycleStatus):
        raise InvalidLifecycleTransition(
            f"текущий статус некорректен: {current!r}")
    allowed = sorted(
        op for (status, op) in LIFECYCLE_TRANSITIONS if status is current)
    key = (current, operation)
    if key not in LIFECYCLE_TRANSITIONS:
        raise InvalidLifecycleTransition(
            f"переход запрещён: {current.value} --{operation}-->? "
            f"(операция '{operation}' не определена для статуса "
            f"{current.value}; допустимо: "
            + (", ".join(allowed) if allowed else "нет") + ")")
    return LIFECYCLE_TRANSITIONS[key]


# --- политика восстановления snapshot (корректировка H.3.1) -------------------

# Статус экземпляра, В который выполняется восстановление: заранее
# подготовленный экземпляр = CREATED -> initialize() -> INITIALIZED.
RESTORE_TARGET_STATUS = LifecycleStatus.INITIALIZED

# Статусы источника snapshot, ДОПУСТИМЫЕ для восстановления.
SNAPSHOT_STATUSES_RESTORE_ALLOWED = (
    LifecycleStatus.INITIALIZED,
    LifecycleStatus.ACTIVE,
    LifecycleStatus.PAUSED,
)

# Статусы источника snapshot, ЗАПРЕЩЕННЫЕ для восстановления (с
# обоснованием; сообщение ошибки собирается из этого словаря).
SNAPSHOT_STATUSES_RESTORE_FORBIDDEN = {
    LifecycleStatus.FAILED:
        "восстановление FAILED snapshot запрещено: состояние аварийно "
        "завершённого экземпляра не может быть продолжено в другом "
        "экземпляре (продолжение исполнения в обход FAILED невозможно)",
    LifecycleStatus.COMPLETED:
        "восстановление COMPLETED snapshot запрещено: штатно завершённое "
        "исполнение не продолжается (обход COMPLETED невозможен)",
    LifecycleStatus.RESET:
        "восстановление RESET snapshot запрещено: снимок сброшенного "
        "состояния не содержит накопленного исполнения — восстанавливать "
        "нечего (сброс воспроизводится явно: reset() + initialize())",
    LifecycleStatus.CREATED:
        "восстановление CREATED snapshot невозможно: в статусе CREATED "
        "состояние ещё не существует и snapshot не снимается",
}


def allowed_operations(current: LifecycleStatus) -> Tuple[str, ...]:
    """Кортеж операций, допустимых в текущем статусе (для диагностики)."""
    return tuple(sorted(
        op for (status, op) in LIFECYCLE_TRANSITIONS if status is current))

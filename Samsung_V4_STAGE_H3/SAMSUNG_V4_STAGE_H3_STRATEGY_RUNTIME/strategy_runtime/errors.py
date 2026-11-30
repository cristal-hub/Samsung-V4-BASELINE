# strategy_runtime/errors.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.3.
# STRATEGY RUNTIME — единая иерархия ошибок (fail-closed).
#
# ПРИНЦИП (ТЗ H.3 §10):
#   * любая ошибка — контролируемая; ни одна из них не приводит к
#     частичному и незаметному изменению состояния экземпляра;
#   * при КРИТИЧЕСКОЙ ошибке целостности экземпляр переводится в
#     определённое безопасное состояние (FAILED) и отказывается
#     продолжать исполнение (продолжение после нарушения целостности
#     состояния запрещено);
#   * никакого «тихого» игнорирования, скрытых подстановок и
#     автоматических починок не существует.
#
# ПЕРЕЧЕНЬ ИЗ ТЗ H.3 §10 (обязательный минимум, имена сохранены
# дословно): InvalidRuntimeIdentity, InvalidLifecycleTransition,
# InvalidEvent, DuplicateEvent, OutOfOrderEvent, InstrumentMismatch,
# UnsupportedBlock, BlockExecutionError, StateIntegrityError,
# StateVersionMismatch, DefinitionProfileMismatch,
# PassportValidationError.
#
# БЕЗОПАСНОСТЬ: только stdlib; никаких сетевых/файловых/брокерских
# операций; чтения окружения нет.

from __future__ import annotations


class StrategyRuntimeError(Exception):
    """Базовая ошибка Strategy Runtime (Stage H.3, fail-closed)."""


class InvalidRuntimeIdentity(StrategyRuntimeError):
    """Некорректная или конфликтующая идентичность Runtime Instance.

    Возникает при: невалидных идентификаторах (runtime_instance_id,
    instrument_id, execution_run_id), несоответствии hash-полей,
    повторном использовании runtime_instance_id или дубликате ключа
    (execution_run_id, instrument_id, definition_hash, profile_hash).
    """


class InvalidLifecycleTransition(StrategyRuntimeError):
    """Недопустимый переход жизненного цикла или операция в этом статусе.

    Любой переход, отсутствующий в явной таблице
    LIFECYCLE_TRANSITIONS, отклоняется контролируемой ошибкой
    (неявные переходы запрещены, ТЗ H.3 §5).
    """


class InvalidEvent(StrategyRuntimeError):
    """Событие не соответствует контракту (структура, тип, payload)."""


class DuplicateEvent(StrategyRuntimeError):
    """Повторная доставка event_id, уже обработанного экземпляром.

    Обработка одного event_id дважды запрещена; состояние не меняется.
    """


class OutOfOrderEvent(StrategyRuntimeError):
    """Нарушение последовательности или временного порядка событий.

    Ожидается строгая непрерывная последовательность
    (sequence_number = предыдущий + 1) и немонотонность времени
    запрещена. События «задним числом» молча не принимаются.
    """


class InstrumentMismatch(StrategyRuntimeError):
    """Событие принадлежит другому инструменту.

    Экземпляр обрабатывает события только своего instrument_id.
    """


class ExecutionRunMismatch(StrategyRuntimeError):
    """Событие принадлежит другому execution run (корректировка H.3.1).

    Каждое событие несёт явную проверяемую привязку execution_run_id;
    экземпляр принимает только события СВОЕГО прогона. Событие одного
    execution_run_id не принимается экземпляром другого execution_run_id
    даже при совпадающем instrument_id. Состояние, trace и
    state_version при отказе не меняются.
    """


class UnsupportedBlock(StrategyRuntimeError):
    """Стратегический блок не имеет исполнительной реализации.

    Наличие блока в реестре спецификаций НЕ означает исполняемость
    (ТЗ H.3 §8): SPECIFIED ONLY блоки исполнению не подлежат; для
    исполнения требуется явная регистрация реализации в Executive
    Block Registry, совместимая со спецификацией (block_id,
    block_version, stateful, outputs, params).
    """


class ExecutiveBlockRegistrationError(StrategyRuntimeError):
    """Некорректная регистрация исполнительной реализации блока.

    Дубликат (block_id, block_version), несоответствие спецификации
    (stateful/outputs/params) или ссылка реализации на блок, которого
    нет в реестре спецификаций.
    """


class BlockExecutionError(StrategyRuntimeError):
    """Ошибка исполнения одного блока.

    Исполнение транзакционно: при ошибке любого блока обновление
    состояния экземпляра НЕ применяется (состояние остаётся ровно
    тем же, каким было до события).
    """


class StateIntegrityError(StrategyRuntimeError):
    """Нарушение целостности состояния.

    Повреждённый snapshot, несовпадение identity, некорректная
    структура состояния или нарушение инвариантов после обновления.
    Продолжение исполнения после такого нарушения ЗАПРЕЩЕНО:
    экземпляр переводится в FAILED (fail-closed, ТЗ H.3 §10).
    """


class StateVersionMismatch(StrategyRuntimeError):
    """Несовместимая версия схемы состояния или snapshot.

    Восстановление состояния другого формата запрещено: никакой
    автоматической миграции не существует.
    """


class DefinitionProfileMismatch(StrategyRuntimeError):
    """Parameter Profile не соответствует Definition.

    Несовпадение strategy_id/strategy_version, непокрытие параметров
    или отказ валидации профиля против definition/реестра.
    """


class PassportValidationError(StrategyRuntimeError):
    """Strategy Passport не прошёл проверку совместимости.

    Паспорт обязан соответствовать Definition и реестру (проверка
    через принятый контракт H.2 verify_passport); любое расхождение —
    отказ, никакой «частичной совместимости» (ТЗ H.3 §3.3).
    """

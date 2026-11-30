# active_selection/manager.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# ActiveSelectionManager — единственная точка назначения профиля.
#
# ПОЛНЫЙ FAIL-CLOSED КОНТУР АКТИВАЦИИ (ТЗ §8):
#   1. strategy_id + strategy_version существуют в DefinitionStore;
#   2. (profile_id, profile_version) существует в ProfileStore;
#   3. профиль привязан к ТОЙ ЖЕ версии стратегии;
#   4. профиль ПОЛНОСТЬЮ валидируется против definition и реестра
#      (значения — публичным API Stage A; валидация в момент активации,
#      не «на доверии» к моменту сохранения);
#   5. config_hash вычисляется заново Stage A и записывается в запись;
#   6. запись иммутабельно добавляется в append-only журнал.
#
# ТЗ §8 правило 7: отсутствие корректного назначения не приводит к
# выбору случайного профиля — current_*() возвращает NoActiveSelectionError.

from __future__ import annotations

from typing import Optional, Tuple

from validators.errors import SelectionError
from validators.persistence import verify_document_stamp

from block_registry.registry import BlockRegistry
from parameter_profiles.model import ParameterProfile
from parameter_profiles.store import ProfileStore
from parameter_profiles.validate import profile_hash_of, validate_profile
from strategy_definitions.store import DefinitionStore

from .log import SelectionLog, now_utc_iso
from .model import SelectionRecord


class ActiveSelectionManager:
    """MANUAL-назначение профилей с полной валидацией (Stage H.2)."""

    def __init__(self,
                 definitions: DefinitionStore,
                 profiles: ProfileStore,
                 registry: BlockRegistry,
                 log: "Optional[SelectionLog]" = None) -> None:
        if not isinstance(definitions, DefinitionStore):
            raise SelectionError(
                "manager: требуется DefinitionStore (strategy_definitions)")
        if not isinstance(profiles, ProfileStore):
            raise SelectionError(
                "manager: требуется ProfileStore (parameter_profiles)")
        if not isinstance(registry, BlockRegistry):
            raise SelectionError(
                "manager: требуется BlockRegistry (block_registry)")
        self._definitions = definitions
        self._profiles = profiles
        self._registry = registry
        self._log = log if log is not None else SelectionLog()

    # --- назначение ---------------------------------------------------------

    def activate(self, *,
                 strategy_id: str,
                 strategy_version: str,
                 profile_id: str,
                 profile_version: str,
                 scope: "Mapping[str, object] | str" = "GLOBAL",
                 activated_at_utc: "Optional[str]" = None,
                 activated_by: str = "manual") -> SelectionRecord:
        """Явное MANUAL-назначение профиля (fail-closed, валидация до
        записи). scope: "GLOBAL" либо {"scope_type": "INSTRUMENT",
        "figi": ..., "ticker": ...}."""
        if not isinstance(strategy_id, str) or \
                not isinstance(strategy_version, str) or \
                not isinstance(profile_id, str) or \
                not isinstance(profile_version, str):
            raise SelectionError(
                "activate: strategy_id/strategy_version/profile_id/"
                "profile_version обязаны быть строками")

        # 1. Definition существует (точная версия). Ошибка слоя хранения
        #    оборачивается в SelectionError (контракт слоя назначения).
        try:
            definition = self._definitions.require(
                strategy_id, strategy_version)
        except Exception as exc:
            from validators.errors import DefinitionError
            if isinstance(exc, DefinitionError):
                raise SelectionError(str(exc)) from exc
            raise

        # 2. Профиль существует (точная версия).
        try:
            profile = self._profiles.require(
                strategy_id, profile_id, profile_version)
        except Exception as exc:
            from validators.errors import ProfileError
            if isinstance(exc, ProfileError):
                raise SelectionError(str(exc)) from exc
            raise

        # 3-4. Полная валидация профиля против definition + реестра.
        try:
            validated = validate_profile(profile, definition, self._registry)
        except Exception as exc:
            from validators.errors import ProfileError
            if isinstance(exc, ProfileError):
                raise SelectionError(str(exc)) from exc
            raise

        # 5. scope и метаданные.
        scope_payload = self._normalize_scope(scope)
        stamp = self._profile_content_sha256(profile)
        moment = activated_at_utc if activated_at_utc is not None \
            else now_utc_iso()
        record = SelectionRecord(
            selection_id=f"SEL-{self._log.history().__len__() + 1:06d}",
            selection_mode="MANUAL",
            strategy_id=strategy_id,
            strategy_version=strategy_version,
            profile_id=profile_id,
            profile_version=profile_version,
            scope=scope_payload,
            profile_hash=validated.profile_hash,
            profile_content_sha256=stamp,
            config_hash=validated.config_hash,
            activated_at_utc=moment,
            activated_by=activated_by,
        )
        # from_mapping повторно валидирует все поля (конструктор валиден
        # по построению, но fail-closed требует двойной контроль).
        record = SelectionRecord.from_mapping(record.as_dict())
        self._log.append(record)
        return record

    # --- запросы -------------------------------------------------------------

    def current_for_instrument(self, figi: str, ticker: str) -> SelectionRecord:
        """Какой профиль назначен инструменту (ТЗ §8 требование 6)."""
        return self._log.current_for_instrument(figi, ticker)

    def current_global(self) -> SelectionRecord:
        return self._log.current_global()

    def history(self) -> Tuple[SelectionRecord, ...]:
        """Полная история переключений (append-only, иммутабельна)."""
        return self._log.history()

    def history_for_instrument(self, figi: str,
                               ticker: str) -> Tuple[SelectionRecord, ...]:
        return self._log.history_for_instrument(figi, ticker)

    # --- внутреннее -------------------------------------------------------------

    @staticmethod
    def _normalize_scope(scope) -> dict:
        if isinstance(scope, str) and scope == "GLOBAL":
            return {"scope_type": "GLOBAL"}
        if isinstance(scope, dict):
            # Валидация scope через строгие правила модели.
            from .model import _validate_scope
            return _validate_scope(scope)
        raise SelectionError(
            "scope: ожидается 'GLOBAL' либо отображение "
            "{'scope_type': 'INSTRUMENT', 'figi': ..., 'ticker': ...}; "
            f"получено {type(scope).__name__}")

    @staticmethod
    def _profile_content_sha256(profile: ParameterProfile) -> str:
        """content_sha256 профиля как документа (целостность артефакта,
        который активируется). Профиль, сохранённый через save_profile,
        несёт тот же штамп (по содержимому документа без штампа);
        повторное вычисление по текущему содержимому даёт контроль
        целостности при активации."""
        from validators.persistence import stamp_document
        document = profile.as_dict()
        stamped = stamp_document(document)
        return stamped["content_sha256"]

# block_registry/model.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2 (+ ИСПРАВЛЕНИЕ H.2.1).
# Модель записи реестра блоков: семейства, статусы жизненного цикла,
# подтверждения совместимости с движками (engine endorsements).
#
# ИЗМЕНЕНИЕ H.2.1 (DEEP IMMUTABILITY, ТЗ H.2.1 §6):
#   param_specs хранились как кортеж ПЛОСКИХ копий dict: вложенные
#   значения (например, перечни enum-значений) оставались изменяемыми и
#   разделялись с исходным mapping (аудит H.2.1: запись в
#   param_specs[0]['name'] / ['minimum'] проходила). Теперь param_specs
#   рекурсивно заморожены (deep_freeze); as_dict() отдаёт ОБЫЧНЫЕ
#   JSON-структуры (jsonable_copy — tuple не попадает в документ),
#   material_contract_payload()/catalog_sha256() детерминированы и
#   НЕ изменились (golden-якоря D4). Остальные поля записи — строки/
#   bool/int/tuple-списки строк/Enum — уже глубоко неизменяемы и
#   остаются без изменений (минимальная корректировка).
#
# КРИТИЧЕСКОЕ РАЗДЕЛЕНИЕ (ТЗ H.2 §6):
#   «Наличие блока в каталоге не означает, что он уже реализован или
#   поддерживается историческим движком». Статусы:
#     SPECIFIED     — контракт и назначение описаны;
#     REGISTERED    — зарегистрирован в каталоге;
#     IMPLEMENTED   — есть реальная реализация (обязателен implementation_ref);
#     TESTED        — прошёл необходимые тесты;
#     ENGINE_SUPPORTED — подтверждена совместимость с КОНКРЕТНЫМ движком.
#   ENGINE_SUPPORTED присваивается ТОЛЬКО при наличии записи engine
#   endorsement (engine_id + evidence). В Stage H.2 ни одного
#   ENGINE_SUPPORTED не существует: исполняющий слой блоков появится
#   в H.3/H.5, а поддержка Stage E — в H.4 (см. IMPLEMENTATION_ROADMAP).
#
# Запись реестра ИММУТАБЕЛЬНА. Повышение статуса — отдельная операция
# promote() с проверкой монотонности и НЕИЗМЕННОСТИ материального
# контракта (изменение контракта = НОВАЯ версия блока, прецедент §5
# STRATEGY_BLOCK_CATALOG_AND_CONTRACTS.md H.1.1).

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Mapping, Tuple

from validators.errors import RegistryError
from validators.immutability import deep_freeze, jsonable_copy
from validators.ids import require_id, require_semver, require_iso_utc
from validators.require import (
    require_str, require_bool, require_int, require_mapping,
    require_str_list, check_unknown_keys,
)

# Версия контракта блока (поле каждой записи).
BLOCK_CONTRACT_VERSION = "block_contract_v1"

# Версия схемы каталога.
BLOCK_CATALOG_SCHEMA_VERSION = "block_catalog_v1"

# Семейства каталога (ТЗ H.2 §6 — ровно восемь, закрытый перечень
# СЕМЕЙСТВ; сами блоки и их количество расширяемы без смены формата).
class BlockFamily(str, enum.Enum):
    TREND = "trend"
    MOMENTUM = "momentum"
    VOLATILITY = "volatility"
    BREAKOUT_PRICE_STRUCTURE = "breakout_price_structure"
    VOLUME = "volume"
    ENTRY_CONFIRMATION = "entry_confirmation"
    POSITION_MANAGEMENT_EXIT = "position_management_exit"
    RISK_DECLARATION = "risk_declaration"


# Статусы жизненного цикла блока (порядок = допустимое направление
# повышения статуса).
class BlockStatus(str, enum.Enum):
    SPECIFIED = "SPECIFIED"
    REGISTERED = "REGISTERED"
    IMPLEMENTED = "IMPLEMENTED"
    TESTED = "TESTED"
    ENGINE_SUPPORTED = "ENGINE_SUPPORTED"


_STATUS_ORDER = {
    BlockStatus.SPECIFIED: 0,
    BlockStatus.REGISTERED: 1,
    BlockStatus.IMPLEMENTED: 2,
    BlockStatus.TESTED: 3,
    BlockStatus.ENGINE_SUPPORTED: 4,
}

_ENGINE_COMPAT_KEYS = frozenset({"supported", "engines", "notes"})
_ENTRY_KEYS = frozenset({
    "block_id", "block_version", "family", "purpose", "inputs", "outputs",
    "param_specs", "required_history_hint", "stateful",
    "state_requirements", "historical_engine_compatibility",
    "usage_constraints", "contract_version", "status", "fixture",
    "implementation_ref",
})


@dataclass(frozen=True)
class EngineEndorsement:
    """Подтверждение совместимости блока с КОНКРЕТНЫМ движком.

    Наличие блока в реестре само по себе НЕ даёт права на статус
    ENGINE_SUPPORTED (ТЗ H.2 §6): требуется отдельная запись с
    evidence. В Stage H.2 таких записей НЕ поставляется; механизм
    проверяется тестами на синтетическом подтверждении.
    """
    engine_id: str
    endorsement_ref: str          # ссылка на evidence (тест/аудит/протокол)
    endorsed_by: str
    endorsed_at_utc: str          # МЕТАДАННЫЕ подтверждения (не в хешах)

    def as_dict(self) -> dict:
        return {
            "engine_id": self.engine_id,
            "endorsement_ref": self.endorsement_ref,
            "endorsed_by": self.endorsed_by,
            "endorsed_at_utc": self.endorsed_at_utc,
        }

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "EngineEndorsement":
        require_mapping(mapping, "engine endorsement", error=RegistryError)
        check_unknown_keys(mapping, {"engine_id", "endorsement_ref",
                                     "endorsed_by", "endorsed_at_utc"},
                           "engine endorsement", error=RegistryError)
        return cls(
            engine_id=require_id(mapping.get("engine_id"), "engine_id",
                                 error=RegistryError),
            endorsement_ref=require_str(mapping.get("endorsement_ref"),
                                        "endorsement_ref", max_len=256,
                                        error=RegistryError),
            endorsed_by=require_str(mapping.get("endorsed_by"),
                                    "endorsed_by", max_len=128,
                                    error=RegistryError),
            endorsed_at_utc=require_iso_utc(mapping.get("endorsed_at_utc"),
                                            "endorsed_at_utc",
                                            error=RegistryError),
        )


@dataclass(frozen=True)
class BlockRegistration:
    """Иммутабельная запись реестра блоков (одна на (block_id, version)).

    param_specs — dict-форма ParamSpec (совместима с Stage A); реестр
    НЕ валидирует ЗНАЧЕНИЯ параметров: это делает публичный API Stage A
    при валидации профилей (compat.stage_a_bridge).
    """
    block_id: str
    block_version: str
    family: BlockFamily
    purpose: str
    inputs: Tuple[str, ...]
    outputs: Tuple[str, ...]
    param_specs: Tuple[Mapping[str, Any], ...]
    required_history_hint: int
    stateful: bool
    state_requirements: Tuple[str, ...]
    engine_supported: bool
    engine_ids: Tuple[str, ...]
    engine_compatibility_notes: str
    usage_constraints: Tuple[str, ...]
    status: BlockStatus
    fixture: bool
    implementation_ref: "str | None" = None
    endorsements: Tuple[EngineEndorsement, ...] = field(default=())
    contract_version: str = BLOCK_CONTRACT_VERSION

    def as_dict(self) -> dict:
        """Каноническая dict-форма (для каталогов и хеширования).

        H.2.1: param_specs копируются через jsonable_copy — результат
        состоит из обычных dict/list (внутренние tuple/mappingproxy не
        попадают в документ), канонический JSON идентичен H.2.
        """
        return {
            "block_id": self.block_id,
            "block_version": self.block_version,
            "family": self.family.value,
            "purpose": self.purpose,
            "inputs": list(self.inputs),
            "outputs": list(self.outputs),
            "param_specs": [jsonable_copy(spec)
                            for spec in self.param_specs],
            "required_history_hint": self.required_history_hint,
            "stateful": self.stateful,
            "state_requirements": list(self.state_requirements),
            "historical_engine_compatibility": {
                "supported": self.engine_supported,
                "engines": list(self.engine_ids),
                "notes": self.engine_compatibility_notes,
            },
            "usage_constraints": list(self.usage_constraints),
            "contract_version": self.contract_version,
            "status": self.status.value,
            "fixture": self.fixture,
            "implementation_ref": self.implementation_ref,
        }

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "BlockRegistration":
        """Строгая сборка записи из отображения (fail-closed)."""
        require_mapping(mapping, "block registration", error=RegistryError)
        check_unknown_keys(mapping, _ENTRY_KEYS, "block registration",
                           error=RegistryError)
        for required_key in ("block_id", "block_version", "family",
                             "purpose", "inputs", "outputs", "param_specs",
                             "required_history_hint", "stateful",
                             "state_requirements",
                             "historical_engine_compatibility",
                             "usage_constraints", "contract_version",
                             "status", "fixture"):
            if required_key not in mapping:
                raise RegistryError(
                    f"block registration: отсутствует обязательное поле "
                    f"'{required_key}'")
        block_id = require_id(mapping["block_id"], "block_id",
                              error=RegistryError)
        block_version = require_semver(mapping["block_version"],
                                       "block_version", error=RegistryError)
        family_value = mapping["family"]
        try:
            family = BlockFamily(family_value)
        except ValueError as exc:
            raise RegistryError(
                f"{block_id}: неизвестное семейство {family_value!r}; "
                "допустимо ровно 8 семейств ТЗ §6: "
                + ", ".join(f.value for f in BlockFamily)) from exc
        purpose = require_str(mapping["purpose"], "purpose", max_len=1024,
                              error=RegistryError)
        inputs = tuple(require_str_list(mapping["inputs"], "inputs",
                                        max_len=32,
                                        error=RegistryError))
        outputs = tuple(require_str_list(mapping["outputs"], "outputs",
                                         max_len=32,
                                         error=RegistryError))
        specs_mapping = mapping["param_specs"]
        if not isinstance(specs_mapping, list):
            raise RegistryError(
                f"{block_id}: param_specs должен быть списком")
        from validators.ids import require_block_param_name
        seen_names = set()
        for index, spec in enumerate(specs_mapping):
            require_mapping(spec, f"param_specs[{index}]",
                            error=RegistryError)
            if "name" not in spec:
                raise RegistryError(
                    f"{block_id}: param_specs[{index}] без имени")
            param_name = require_block_param_name(
                spec.get("name"), f"{block_id}.param_specs[{index}].name",
                error=RegistryError)
            if param_name in seen_names:
                raise RegistryError(
                    f"{block_id}: дубликат имени параметра {param_name!r} "
                    "в param_specs")
            seen_names.add(param_name)
        required_history = require_int(mapping["required_history_hint"],
                                       "required_history_hint", minimum=0,
                                       error=RegistryError)
        stateful = require_bool(mapping["stateful"], "stateful",
                                error=RegistryError)
        state_reqs = tuple(require_str_list(mapping["state_requirements"],
                                            "state_requirements",
                                            max_len=16,
                                            error=RegistryError))
        if not stateful and state_reqs:
            raise RegistryError(
                f"{block_id}: stateful=false, но state_requirements "
                "непуст — противоречивая запись (fail-closed)")
        if stateful and not state_reqs:
            raise RegistryError(
                f"{block_id}: stateful=true обязателен непустой перечень "
                "state_requirements (ТЗ H.2 §11: stateful-блоки явно "
                "объявляют требования к состоянию)")
        compat = require_mapping(mapping["historical_engine_compatibility"],
                                 "historical_engine_compatibility",
                                 error=RegistryError)
        check_unknown_keys(compat, _ENGINE_COMPAT_KEYS,
                           "historical_engine_compatibility",
                           error=RegistryError)
        engine_supported = require_bool(compat.get("supported"),
                                        "historical_engine_compatibility"
                                        ".supported", error=RegistryError)
        engine_ids = tuple(require_str_list(compat.get("engines", []),
                                            "historical_engine_compatibility"
                                            ".engines", max_len=8,
                                            error=RegistryError))
        notes = require_str(compat.get("notes", ""),
                            "historical_engine_compatibility.notes",
                            max_len=1024, allow_empty=True,
                            error=RegistryError)
        usage = tuple(require_str_list(mapping["usage_constraints"],
                                       "usage_constraints", max_len=16,
                                       error=RegistryError))
        contract_version = require_str(mapping["contract_version"],
                                       "contract_version", max_len=64,
                                       error=RegistryError)
        if contract_version != BLOCK_CONTRACT_VERSION:
            raise RegistryError(
                f"{block_id}: contract_version {contract_version!r} не "
                f"поддерживается; поддерживается ровно "
                f"{BLOCK_CONTRACT_VERSION!r} (fail-closed)")
        status_value = mapping["status"]
        try:
            status = BlockStatus(status_value)
        except ValueError as exc:
            raise RegistryError(
                f"{block_id}: неизвестный статус {status_value!r}; "
                "допустимо: "
                + ", ".join(s.value for s in BlockStatus)) from exc
        fixture = require_bool(mapping["fixture"], "fixture",
                               error=RegistryError)
        implementation_ref = mapping.get("implementation_ref", None)
        if implementation_ref is not None:
            implementation_ref = require_str(
                implementation_ref, "implementation_ref", max_len=256,
                error=RegistryError)

        # Статусные правила (ТЗ H.2 §6):
        if status in (BlockStatus.IMPLEMENTED, BlockStatus.TESTED,
                      BlockStatus.ENGINE_SUPPORTED) and \
                implementation_ref is None:
            raise RegistryError(
                f"{block_id}: статус {status.value} требует "
                "implementation_ref (ссылку на реальную реализацию); "
                "объявлять реализацию без неё запрещено")
        if status is BlockStatus.ENGINE_SUPPORTED:
            if not engine_supported or not engine_ids:
                raise RegistryError(
                    f"{block_id}: статус ENGINE_SUPPORTED требует "
                    "historical_engine_compatibility.supported=true и "
                    "непустого перечня engines (ТЗ §6: запрет ложного "
                    "ENGINE_SUPPORTED)")
        if engine_supported and status is not BlockStatus.ENGINE_SUPPORTED:
            raise RegistryError(
                f"{block_id}: historical_engine_compatibility.supported="
                "true допустим ТОЛЬКО при статусе ENGINE_SUPPORTED "
                "(наличие в каталоге не подтверждает движок)")
        if status is BlockStatus.SPECIFIED and fixture:
            raise RegistryError(
                f"{block_id}: тестовая fixture не может иметь статус "
                "SPECIFIED (fixtures существуют только в реестре)")
        return cls(
            block_id=block_id,
            block_version=block_version,
            family=family,
            purpose=purpose,
            inputs=inputs,
            outputs=outputs,
            param_specs=tuple(dict(spec) for spec in specs_mapping),
            required_history_hint=required_history,
            stateful=stateful,
            state_requirements=state_reqs,
            engine_supported=engine_supported,
            engine_ids=engine_ids,
            engine_compatibility_notes=notes,
            usage_constraints=usage,
            status=status,
            fixture=fixture,
            implementation_ref=implementation_ref,
        )

    def __post_init__(self) -> None:
        # Глубокая (рекурсивная) неизменяемость param_specs (исправление
        # H.2.1, ТЗ §6): вложенные значения каждой спецификации (в том
        # числе перечни допустимых значений) замораживаются; запись через
        # запись.param_specs[i][...] невозможна на любом уровне.
        object.__setattr__(
            self, "param_specs",
            tuple(deep_freeze(dict(spec)) for spec in self.param_specs))

    def material_contract_payload(self) -> dict:
        """Материальный контракт записи (для promote-проверок).

        Сравнивается при повышении статуса. Исключаются ТОЛЬКО поля,
        которые легитимно меняются ВМЕСТЕ со статусом:
          * status (сам предмет promote);
          * implementation_ref (обязателен с IMPLEMENTED);
          * historical_engine_compatibility (claim о поддержке движком
            обязан быть согласован со статусом и подтверждён
            endorsements).
        ВСЁ остальное (назначение, входы/выходы, param_specs, состояние,
        ограничения, fixture-признак) обязано совпадать побитово —
        иначе изменение контракта = НОВАЯ версия блока.
        """
        payload = self.as_dict()
        payload.pop("status", None)
        payload.pop("implementation_ref", None)
        payload.pop("historical_engine_compatibility", None)
        return payload


def status_rank(status: BlockStatus) -> int:
    return _STATUS_ORDER[status]

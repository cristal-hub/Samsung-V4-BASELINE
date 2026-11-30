# parameter_profiles/model.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2 (+ ИСПРАВЛЕНИЕ H.2.1).
# Профиль параметров пользователя (Parameter Profile).
#
# ИЗМЕНЕНИЕ H.2.1 (DEEP IMMUTABILITY, ТЗ H.2.1 §6):
#   Равно как в Definition, защита внешнего словаря была НЕДОСТАТОЧНА:
#   param_spec_bindings[i].source оставался изменяемым dict (аудит H.2.1:
#   запись в bindings[0]['source']['kind'] проходила). Теперь params и
#   каждая привязка рекурсивно заморожены (deep_freeze: mappingproxy/
#   tuple на каждом уровне); as_dict()/identity_payload() отдают
#   независимые ОБЫЧНЫЕ JSON-копии (jsonable_copy). profile_hash и
#   config_hash НЕ изменились (golden-якоря D4).
#
# ГЛАВНЫЙ ПРИНЦИП (ТЗ H.2 §0/§5): один Definition -> НЕСКОЛЬКО
# независимых профилей. Профиль НЕ изменяет definition; изменение
# параметра создаёт ДРУГУЮ идентичность конфигурации (config_hash
# Stage A); профиль обязан соответствовать КОНКРЕТНОЙ версии стратегии.
#
# Метаданные created_at_utc / notes — ТОЛЬКО метаданные: они НЕ входят
# ни в profile_hash, ни в config_hash (ТЗ §10: отсутствие зависимости
# identity от системного времени). Целостность ФАЙЛА защищает
# content_sha256 (validators.persistence) — он покрывает документ целиком
# без штампа.
#
# Схема: parameter_profile_v1 (полное описание —
# PARAMETER_PROFILE_SCHEMA.md; JSON Schema — schemas/).

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Tuple

from validators.canonical import validate_json_value
from validators.errors import ProfileError
from validators.immutability import deep_freeze, jsonable_copy
from validators.ids import (
    require_id,
    require_iso_utc,
    require_semver,
    split_strategy_param_name,
)
from validators.require import (
    check_unknown_keys,
    require_mapping,
)

PROFILE_SCHEMA_VERSION = "parameter_profile_v1"

PROFILE_KEYS = frozenset({
    "schema_version", "profile_id", "profile_version", "strategy_id",
    "strategy_version", "param_spec_bindings", "params",
    "created_at_utc", "notes",
})
BINDING_KEYS = frozenset({"param_name", "source"})
BINDING_SOURCE_KEYS = frozenset({"kind", "instance_id"})
BINDING_KINDS = frozenset({"block_instance", "definition"})


@dataclass(frozen=True)
class ParameterProfile:
    """Иммутабельный профиль параметров (parameter_profile_v1).

    params — ЗНАЧЕНИЯ параметров (только здесь, не в definition);
    param_spec_bindings — ЯВНЫЕ ссылки на источники ParamSpec-описаний
    каждого параметра (ТЗ §5: «ссылки на соответствующие ParamSpec»).
    """
    schema_version: str
    profile_id: str
    profile_version: str
    strategy_id: str
    strategy_version: str
    param_spec_bindings: Tuple[Mapping[str, Any], ...]
    params: Mapping[str, Any]
    created_at_utc: str
    notes: "str | None" = None

    def as_dict(self) -> dict:
        """Независимая JSON-совместимая копия профиля (обычные dict/list;
        H.2.1: jsonable_copy — внутренние представления не попадают в
        документ, изменение копии не влияет на профиль)."""
        document: "dict[str, Any]" = {
            "schema_version": self.schema_version,
            "profile_id": self.profile_id,
            "profile_version": self.profile_version,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "param_spec_bindings": [
                jsonable_copy(binding) for binding in self.param_spec_bindings],
            "params": jsonable_copy(self.params),
            "created_at_utc": self.created_at_utc,
        }
        if self.notes is not None:
            document["notes"] = self.notes
        return document

    def identity_payload(self) -> dict:
        """Состав profile_hash (метаданные created_at_utc/notes исключены).

        Изменение ЛЮБОГО из этих полей -> другой profile_hash (ТЗ §5:
        «Изменение параметра создаёт другую идентичность конфигурации»).
        H.2.1: jsonable_copy — канонический JSON не изменился.
        """
        return {
            "schema_version": self.schema_version,
            "profile_id": self.profile_id,
            "profile_version": self.profile_version,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "param_spec_bindings": [
                jsonable_copy(binding) for binding in self.param_spec_bindings],
            "params": jsonable_copy(self.params),
        }

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "ParameterProfile":
        """Строгая сборка профиля (структурная валидация, fail-closed)."""
        require_mapping(mapping, "parameter profile", error=ProfileError)
        validate_json_value(mapping, "parameter profile")
        check_unknown_keys(mapping, PROFILE_KEYS, "parameter profile",
                           error=ProfileError)
        for required_key in ("schema_version", "profile_id",
                             "profile_version", "strategy_id",
                             "strategy_version", "param_spec_bindings",
                             "params", "created_at_utc"):
            if required_key not in mapping:
                raise ProfileError(
                    f"parameter profile: отсутствует обязательное поле "
                    f"'{required_key}'")
        if mapping["schema_version"] != PROFILE_SCHEMA_VERSION:
            raise ProfileError(
                "parameter profile: schema_version "
                f"{mapping['schema_version']!r} не поддерживается; "
                "поддерживается ровно "
                f"{PROFILE_SCHEMA_VERSION!r} (профиль от другой схемы НЕ "
                "применяется автоматически, fail-closed)")
        profile_id = require_id(mapping["profile_id"], "profile_id",
                                error=ProfileError)
        profile_version = require_semver(mapping["profile_version"],
                                         "profile_version",
                                         error=ProfileError)
        strategy_id = require_id(mapping["strategy_id"], "strategy_id",
                                 error=ProfileError)
        strategy_version = require_semver(mapping["strategy_version"],
                                          "strategy_version",
                                          error=ProfileError)
        created_at_utc = require_iso_utc(mapping["created_at_utc"],
                                         "created_at_utc",
                                         error=ProfileError)
        notes = mapping.get("notes", None)
        if notes is not None:
            from validators.require import require_str
            notes = require_str(notes, "notes", max_len=1024,
                                error=ProfileError)

        bindings_raw = mapping["param_spec_bindings"]
        if not isinstance(bindings_raw, list):
            raise ProfileError(
                "param_spec_bindings: ожидается список привязок; получено "
                f"{type(bindings_raw).__name__}")
        seen_params = set()
        bindings: "list[dict]" = []
        for index, binding in enumerate(bindings_raw):
            where = f"param_spec_bindings[{index}]"
            require_mapping(binding, where, error=ProfileError)
            check_unknown_keys(binding, BINDING_KEYS, where,
                               error=ProfileError)
            for key in ("param_name", "source"):
                if key not in binding:
                    raise ProfileError(f"{where}: отсутствует '{key}'")
            param_name = binding["param_name"]
            from validators.ids import require_strategy_param_name
            require_strategy_param_name(
                param_name, f"{where}.param_name", error=ProfileError)
            if param_name in seen_params:
                raise ProfileError(
                    f"param_spec_bindings: дубликат привязки для "
                    f"{param_name!r}")
            seen_params.add(param_name)
            source = require_mapping(binding["source"], f"{where}.source",
                                     error=ProfileError)
            check_unknown_keys(source, BINDING_SOURCE_KEYS,
                               f"{where}.source", error=ProfileError)
            kind = source.get("kind")
            if kind not in BINDING_KINDS:
                raise ProfileError(
                    f"{where}.source.kind: неизвестный вид источника "
                    f"{kind!r}; допустимо: "
                    + ", ".join(sorted(BINDING_KINDS)))
            split = split_strategy_param_name(param_name)
            if kind == "block_instance":
                if split is None:
                    raise ProfileError(
                        f"{where}: kind=block_instance требует имя вида "
                        f"'<instance_id>.<param>'; получено {param_name!r}")
                instance_id = source.get("instance_id")
                if instance_id != split[0]:
                    raise ProfileError(
                        f"{where}: source.instance_id {instance_id!r} не "
                        f"совпадает с префиксом имени {param_name!r}")
            else:
                if split is not None:
                    raise ProfileError(
                        f"{where}: kind=definition требует имя параметра "
                        f"без точки; получено {param_name!r}")
                if "instance_id" in source:
                    raise ProfileError(
                        f"{where}: kind=definition не допускает "
                        "source.instance_id")
            bindings.append({
                "param_name": param_name,
                "source": dict(source),
            })

        params_raw = mapping["params"]
        params = require_mapping(params_raw, "params", error=ProfileError)
        if not params:
            raise ProfileError(
                "params: пустой профиль параметров недопустим "
                "(отсутствующие обязательные параметры — ошибка, "
                "fail-closed)")

        return cls(
            schema_version=mapping["schema_version"],
            profile_id=profile_id,
            profile_version=profile_version,
            strategy_id=strategy_id,
            strategy_version=strategy_version,
            param_spec_bindings=tuple(bindings),
            params=dict(params),
            created_at_utc=created_at_utc,
            notes=notes,
        )

    def __post_init__(self) -> None:
        # Глубокая (рекурсивная) неизменяемость (исправление H.2.1, ТЗ §6):
        # params и каждая привязка замораживаются на ВСЕХ уровнях
        # вложенности (mappingproxy/tuple), а не только внешний словарь.
        # Контейнеры пересоздаются — внешние ссылки не разделяются с
        # профилем; не-JSON значения и циклы отклоняются (fail-closed).
        object.__setattr__(self, "params", deep_freeze(self.params))
        object.__setattr__(
            self, "param_spec_bindings",
            tuple(deep_freeze(dict(binding))
                  for binding in self.param_spec_bindings))

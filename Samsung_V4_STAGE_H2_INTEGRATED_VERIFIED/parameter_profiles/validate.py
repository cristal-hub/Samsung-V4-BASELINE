# parameter_profiles/validate.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Валидация профиля против Definition и реестра блоков.
#
# ВАЛИДАЦИЯ ЗНАЧЕНИЙ — ТОЛЬКО через публичный API Stage A
# (validate_params_against_specs / normalize_params_by_specs /
# compute_config_hash; compat.stage_a_bridge). ТЗ §5: «Не создавать
# вторую несовместимую систему описания параметров».
#
# ПРАВИЛА (ТЗ §5, все fail-closed):
#   1. стратегия и ВЕРСИЯ профиля соответствуют definition
#      (несовпадение версии — ошибка);
#   2. отсутствующие обязательные параметры — ошибка;
#   3. неизвестные параметры — ошибка;
#   4. неверный тип/диапазон/enum — ошибка (Stage A);
#   5. никаких скрытых подстановок значений;
#   6. привязки ParamSpec покрывают params 1:1 в обе стороны.

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping

from validators.errors import ProfileError
from validators.canonical import canonical_sha256

from compat import stage_a_bridge
from block_registry.registry import BlockRegistry
from strategy_definitions.model import DefinitionDocument
from strategy_definitions.validate import (
    collect_param_universe,
    validate_references,
)

from .model import ParameterProfile


@dataclass(frozen=True)
class ValidatedProfile:
    """Результат успешной валидации профиля (иммутабельный)."""
    profile: ParameterProfile
    profile_hash: str
    config_hash: str
    normalized_params: Mapping[str, Any]


def profile_hash_of(profile: ParameterProfile) -> str:
    """Детерминированный hash профиля (идентичность КОНФИГУРАЦИОННОГО
    документа; метаданные created_at_utc/notes не входят)."""
    return canonical_sha256(profile.identity_payload())


def validate_profile(profile: ParameterProfile,
                     definition: DefinitionDocument,
                     registry: BlockRegistry) -> ValidatedProfile:
    """Полная валидация профиля против definition + реестра.

    Возвращает ValidatedProfile; любое нарушение — ProfileError
    (частично валидный профиль не существует).
    """
    if not isinstance(profile, ParameterProfile):
        raise ProfileError(
            "validate_profile: ожидается ParameterProfile; получено "
            f"{type(profile).__name__}")

    # 1. Привязка к КОНКРЕТНОЙ версии стратегии (ТЗ §5 правило 4/5).
    if profile.strategy_id != definition.strategy_id:
        raise ProfileError(
            f"profile {profile.profile_id!r}: strategy_id "
            f"{profile.strategy_id!r} не соответствует definition "
            f"{definition.strategy_id!r}")
    if profile.strategy_version != definition.strategy_version:
        raise ProfileError(
            f"profile {profile.profile_id!r}: strategy_version "
            f"{profile.strategy_version!r} не соответствует версии "
            f"definition {definition.strategy_version!r}; автоматическое "
            "применение профиля от другой версии ЗАПРЕЩЕНО")

    # 2. Union-набор параметров стратегии (проверяет ссылки на блоки).
    universe = validate_references(definition, registry)
    declared_names = set(universe)

    # 3. Привязки 1:1 к params в обе стороны (ТЗ §5).
    binding_names = set()
    for index, binding in enumerate(profile.param_spec_bindings):
        param_name = binding["param_name"]
        if param_name not in declared_names:
            raise ProfileError(
                f"profile {profile.profile_id!r}: привязка "
                f"param_spec_bindings[{index}] ссылается на "
                f"необъявленный параметр {param_name!r}")
        binding_names.add(param_name)
    params_names = set(profile.params.keys())
    unknown_params = sorted(params_names - binding_names)
    if unknown_params:
        raise ProfileError(
            f"profile {profile.profile_id!r}: параметры без привязки "
            f"param_spec_bindings: {', '.join(unknown_params)} "
            "(каждое значение обязано иметь явную ссылку на ParamSpec)")
    unbound = sorted(binding_names - params_names)
    if unbound:
        raise ProfileError(
            f"profile {profile.profile_id!r}: привязки без значений в "
            f"params: {', '.join(unbound)}")

    # 4. Валидация значений ПУБЛИЧНЫМ API Stage A (fail-closed).
    specs = []
    for union_name in sorted(universe):
        spec = dict(universe[union_name])
        spec["name"] = union_name
        specs.append(spec)
    stage_a_specs_tuple = stage_a_bridge.param_specs_from_dicts(specs)
    errors = stage_a_bridge.validate_params(
        stage_a_specs_tuple, profile.params)
    if errors:
        raise ProfileError(
            f"profile {profile.profile_id!r}: параметры не прошли "
            "валидацию Stage A: " + "; ".join(errors) +
            " (никаких скрытых подстановок значений не выполняется)")

    # 5. Нормализация и config_hash — РОВНО Stage A.
    normalized = stage_a_bridge.normalize_params(
        stage_a_specs_tuple, profile.params)
    config_hash = stage_a_bridge.compute_config_hash(
        definition.strategy_id, definition.strategy_version, normalized)

    return ValidatedProfile(
        profile=profile,
        profile_hash=profile_hash_of(profile),
        config_hash=config_hash,
        normalized_params=normalized,
    )

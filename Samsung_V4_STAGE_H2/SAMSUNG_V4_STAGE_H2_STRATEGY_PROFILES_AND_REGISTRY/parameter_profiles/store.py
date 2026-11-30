# parameter_profiles/store.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Хранилище профилей параметров (в памяти процесса).
#
# Ключ (strategy_id, profile_id, profile_version). Дубликат — ошибка.
# Один Definition поддерживает несколько профилей (ТЗ §5): ограничений
# на ЧИСЛО профилей нет; profile_id уникален внутри strategy_id, версии
# одного profile_id образуют историю.

from __future__ import annotations

from typing import Any, Mapping, Optional, Tuple

from validators.errors import ProfileError
from validators.persistence import (
    CONTENT_SHA256_KEY,
    load_json_file,
    stamp_document,
    verify_document_stamp,
    write_document_once,
)

from .model import ParameterProfile


class ProfileStore:
    """Явное хранилище профилей по (strategy_id, profile_id, version)."""

    def __init__(self) -> None:
        self._profiles: "dict[tuple[str, str, str], ParameterProfile]" = {}

    def register(self, profile: ParameterProfile) -> None:
        """Явная регистрация профиля. Дубликат ключа — ошибка."""
        if not isinstance(profile, ParameterProfile):
            raise ProfileError(
                "profile store: ожидается ParameterProfile; получено "
                f"{type(profile).__name__}")
        key = (profile.strategy_id, profile.profile_id,
               profile.profile_version)
        if key in self._profiles:
            raise ProfileError(
                f"{profile.strategy_id}:{profile.profile_id}:"
                f"{profile.profile_version}: профиль уже сохранён "
                "(изменение профиля = НОВЫЙ profile_version; тихая "
                "перезапись запрещена)")
        self._profiles[key] = profile

    def register_from_mapping(self, mapping: Mapping[str, Any]) -> ParameterProfile:
        profile = ParameterProfile.from_mapping(mapping)
        self.register(profile)
        return profile

    def has(self, strategy_id: str, profile_id: str,
            profile_version: str) -> bool:
        return (strategy_id, profile_id, profile_version) in self._profiles

    def get(self, strategy_id: str, profile_id: str,
            profile_version: str) -> Optional[ParameterProfile]:
        return self._profiles.get((strategy_id, profile_id,
                                   profile_version))

    def require(self, strategy_id: str, profile_id: str,
                profile_version: str) -> ParameterProfile:
        profile = self.get(strategy_id, profile_id, profile_version)
        if profile is None:
            known = sorted(self._profiles)
            raise ProfileError(
                f"неизвестный профиль: {strategy_id!r}:{profile_id!r}:"
                f"{profile_version!r}; сохранены: "
                + (", ".join(f"{s}:{p}:{v}" for s, p, v in known)
                   if known else "нет")
                + " (fail-closed: неизвестная стратегия или профиль — "
                "отказ)")
        return profile

    def profile_ids_of(self, strategy_id: str) -> Tuple[str, ...]:
        return tuple(sorted({profile_id for known_strategy, profile_id, _
                             in self._profiles
                             if known_strategy == strategy_id}))

    def versions_of(self, strategy_id: str,
                    profile_id: str) -> Tuple[str, ...]:
        return tuple(sorted(version
                            for known_strategy, known_profile, version
                            in self._profiles
                            if known_strategy == strategy_id
                            and known_profile == profile_id))

    def count(self) -> int:
        return len(self._profiles)


def save_profile(profile: ParameterProfile, directory: str) -> str:
    """Write-once сохранение профиля с content_sha256."""
    stamped = stamp_document(profile.as_dict())
    filename = (f"{profile.strategy_id}.{profile.profile_id}."
                f"{profile.profile_version}.profile.json")
    return write_document_once(stamped, directory, filename)


def load_profile_file(path: str) -> ParameterProfile:
    """Загрузка профиля с проверкой content_sha256 (fail-closed).

    Штамп целостности проверяется и отделяется перед строгим парсером.
    """
    data = load_json_file(path)
    verify_document_stamp(data)
    data.pop(CONTENT_SHA256_KEY, None)
    return ParameterProfile.from_mapping(data)

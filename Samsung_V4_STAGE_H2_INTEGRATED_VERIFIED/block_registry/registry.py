# block_registry/registry.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Реестр блоков: строгая регистрация, конфликты, статусы, endorsements,
# детерминированный отпечаток каталога.
#
# ПРАВИЛА (ТЗ H.2 §6 и §15):
#   * повторная регистрация того же (block_id, block_version) — ошибка;
#   * дубликат имени параметра внутри блока — ошибка (модель);
#   * статус ENGINE_SUPPORTED без записи endorsement — ошибка
#     (запрет ложного ENGINE_SUPPORTED);
#   * promote() — единственный способ повышения статуса; понижение и
#     «тихая» замена контракта запрещены;
#   * fixtures: записи fixture=true принимаются реестром ТОЛЬКО при
#     allow_fixtures=True (по умолчанию — отказ; тестовые каталоги не
#     смешиваются с рабочими).
#
# Отпечаток реестра: catalog_sha256 = SHA-256 канонического JSON
# отсортированного списка записей; catalog_versions — отсортированный
# кортеж версий каталогов, из которых реестр наполнялся.

from __future__ import annotations

from typing import Iterable, Mapping, Optional, Tuple

from validators.canonical import canonical_sha256
from validators.errors import RegistryError

from .model import (
    BlockRegistration,
    BlockStatus,
    EngineEndorsement,
    status_rank,
)


class BlockRegistry:
    """Иммутабельные записи блоков, индексируемые (block_id, version)."""

    def __init__(self, *, allow_fixtures: bool = False) -> None:
        self._entries: "dict[tuple[str, str], BlockRegistration]" = {}
        self._catalog_versions: "list[str]" = []
        self._allow_fixtures = bool(allow_fixtures)

    # --- регистрация -------------------------------------------------------

    def register(self, entry: Mapping[str, Any] | BlockRegistration, *,
                 catalog_version: "str | None" = None) -> BlockRegistration:
        """Явная регистрация записи блока. Дубликаты запрещены."""
        registration = self._coerce(entry)
        if registration.fixture and not self._allow_fixtures:
            raise RegistryError(
                f"{registration.block_id}: fixture-запись отклонена: "
                "реестр создан с allow_fixtures=False (тестовые каталоги "
                "не смешиваются с рабочими)")
        key = (registration.block_id, registration.block_version)
        if key in self._entries:
            raise RegistryError(
                f"{registration.block_id}:{registration.block_version}: "
                "повторная регистрация запрещена (тихая замена "
                "контракта не существует; изменение контракта = новая "
                "версия блока)")
        self._check_endorsement_coverage(registration)
        self._entries[key] = registration
        if catalog_version is not None and \
                catalog_version not in self._catalog_versions:
            self._catalog_versions.append(catalog_version)
            self._catalog_versions.sort()
        return registration

    def promote(self, entry: Mapping[str, Any],
                endorsements: "Iterable[EngineEndorsement] | None" = None,
                *,
                catalog_version: "str | None" = None) -> BlockRegistration:
        """Повышение статуса СУЩЕСТВУЮЩЕЙ записи (монотонное).

        Контракт записи обязан совпадать побитово (кроме статуса,
        implementation_ref и endorsements); понижение статуса и
        изменение контракта — RegistryError.
        """
        new_registration = self._coerce(entry)
        if endorsements:
            new_registration = BlockRegistration(
                **{
                    **new_registration.__dict__,
                    "endorsements": tuple(endorsements),
                })
        key = (new_registration.block_id, new_registration.block_version)
        if key not in self._entries:
            raise RegistryError(
                f"{new_registration.block_id}:"
                f"{new_registration.block_version}: promote без ранее "
                "зарегистрированной записи невозможен — используйте "
                "register()")
        old = self._entries[key]
        if status_rank(new_registration.status) <= status_rank(old.status):
            raise RegistryError(
                f"{new_registration.block_id}: promote допускает только "
                f"МОНОТОННОЕ повышение статуса: {old.status.value} -> "
                f"{new_registration.status.value} отклонено")
        if new_registration.material_contract_payload() != \
                old.material_contract_payload():
            raise RegistryError(
                f"{new_registration.block_id}: promote с изменённым "
                "контрактом запрещён: изменение материальной части "
                "контракта = НОВАЯ версия блока (ТЗ §6/§7: смена контракта "
                "обязана отражаться в идентичности)")
        self._check_endorsement_coverage(new_registration)
        self._entries[key] = new_registration
        if catalog_version is not None and \
                catalog_version not in self._catalog_versions:
            self._catalog_versions.append(catalog_version)
            self._catalog_versions.sort()
        return new_registration

    def _check_endorsement_coverage(
            self, registration: BlockRegistration) -> None:
        """ENGINE_SUPPORTED допустим ТОЛЬКО с полным покрытием engines
        записями endorsements (ТЗ §6: запрет ложного ENGINE_SUPPORTED).
        Общий для register() и promote()."""
        if registration.status is not BlockStatus.ENGINE_SUPPORTED:
            return
        if not registration.endorsements:
            raise RegistryError(
                f"{registration.block_id}: статус ENGINE_SUPPORTED "
                "без записи engine endorsement запрещён; наличие в "
                "каталоге не подтверждает совместимость с движком "
                "(ТЗ §6)")
        endorsed = {e.engine_id for e in registration.endorsements}
        missing = set(registration.engine_ids) - endorsed
        if missing:
            raise RegistryError(
                f"{registration.block_id}: engines "
                f"{sorted(missing)} не подтверждены endorsements "
                "(запрет ложного ENGINE_SUPPORTED)")

    # --- доступ -------------------------------------------------------------

    def get(self, block_id: str,
            block_version: str) -> Optional[BlockRegistration]:
        return self._entries.get((block_id, block_version))

    def require(self, block_id: str, block_version: str) -> BlockRegistration:
        entry = self.get(block_id, block_version)
        if entry is None:
            known = sorted({block_id for block_id, _ in self._entries})
            raise RegistryError(
                f"неизвестный блок или версия: {block_id!r}:"
                f"{block_version!r}; зарегистрированные block_id: "
                + (", ".join(known) if known else "нет")
                + " (fail-closed: ссылки на незарегистрированные блоки "
                "приводят к отказу)")
        return entry

    def entries(self) -> Tuple[BlockRegistration, ...]:
        return tuple(sorted(self._entries.values(),
                            key=lambda e: (e.block_id, e.block_version)))

    def block_ids(self) -> Tuple[str, ...]:
        return tuple(sorted({block_id for block_id, _ in self._entries}))

    def versions_of(self, block_id: str) -> Tuple[str, ...]:
        return tuple(sorted(version for known_id, version in self._entries
                            if known_id == block_id))

    def count(self) -> int:
        return len(self._entries)

    def catalog_versions(self) -> Tuple[str, ...]:
        return tuple(self._catalog_versions)

    # --- identity ------------------------------------------------------------

    def catalog_sha256(self) -> str:
        """Детерминированный отпечаток содержимого реестра.

        Входит в Strategy Passport и, через него, в identity v2 (ТЗ §7:
        изменение версии блока или контракта меняет идентичность).
        """
        payload = [entry.as_dict() for entry in self.entries()]
        return canonical_sha256(payload)

    # --- внутреннее ------------------------------------------------------------

    @staticmethod
    def _coerce(entry: Mapping[str, Any] | BlockRegistration
                ) -> BlockRegistration:
        if isinstance(entry, BlockRegistration):
            return entry
        return BlockRegistration.from_mapping(entry)

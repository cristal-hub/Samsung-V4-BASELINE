# strategy_passports/verify.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Сверка Strategy Passport с исходным Definition и реестром.
#
# ТЗ H.2 §7: «Сверка паспорта с исходным Definition обязательна.
# Несовпадение -> fail-closed». Паспорт пересобирается заново из
# definition+реестра и сравнивается ПОБИТОВО (canonical JSON); любое
# расхождение, включая чужой/пересчитанный неправильно passport_sha256,
# — PassportMismatchError. Никакой «частичной совместимости».

from __future__ import annotations

from validators.canonical import canonical_json
from validators.errors import PassportMismatchError

from block_registry.registry import BlockRegistry
from strategy_definitions.model import DefinitionDocument

from .builder import StrategyPassport, build_passport


def verify_passport(passport: StrategyPassport,
                    document: DefinitionDocument,
                    registry: BlockRegistry) -> str:
    """Полная сверка паспорта с definition + реестром.

    Возвращает passport_sha256 (подтверждённый). Любое расхождение —
    PassportMismatchError (fail-closed).
    """
    if not isinstance(passport, StrategyPassport):
        raise PassportMismatchError(
            "verify_passport: ожидается StrategyPassport; получено "
            f"{type(passport).__name__}")
    rebuilt = build_passport(document, registry)
    if canonical_json(rebuilt.as_dict()) != canonical_json(passport.as_dict()):
        # Локализация первого различия — для диагностики владельца.
        differences = []
        left = passport.as_dict()
        right = rebuilt.as_dict()
        for key in sorted(set(left) | set(right)):
            value_left = canonical_json(left.get(key))
            value_right = canonical_json(right.get(key))
            if value_left != value_right:
                differences.append(
                    f"{key}: паспорт={value_left[:96]}... "
                    f"фактически={value_right[:96]}...")
        raise PassportMismatchError(
            "Passport НЕ соответствует исходному Definition/реестру "
            "(fail-closed). Различия: " + "; ".join(differences[:8]))
    return passport.passport_sha256


def verify_passport_sha256_integrity(
        passport: StrategyPassport) -> str:
    """Проверка self-hash паспорта без реестра (поле passport_sha256
    равно пересчитанному по остальному содержимому)."""
    from validators.canonical import canonical_sha256
    payload = dict(passport.as_dict())
    declared = payload.pop("passport_sha256")
    actual = canonical_sha256(payload)
    if declared != actual:
        raise PassportMismatchError(
            "passport_sha256 не соответствует содержимому паспорта: "
            f"заявлено {declared}, вычислено {actual} (fail-closed)")
    return declared

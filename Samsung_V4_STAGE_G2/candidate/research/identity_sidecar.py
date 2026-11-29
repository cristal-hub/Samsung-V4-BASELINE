# research/identity_sidecar.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.2.
# RESEARCH RUN ADAPTER & HISTORICAL PIPELINE INTEGRATION.
#
# IDENTITY SIDECAR — отдельная идентификационная запись прогона (ТЗ §7).
#
# Гарантии (ТЗ §7):
#   1. Одинаковые входные настройки и одинаковые данные дают ОДИНАКОВЫЕ
#      хеши идентичности конфигураций (identity core);
#   2. run_id может различаться между отдельными запусками;
#   3. timestamp НЕ входит в хеш конфигурации (только метаданные);
#   4. отсутствующий data_sha256 НЕ подменяется фиктивным значением
#      (data_sha256 фида обязателен и проверяется адаптером);
#   5. данные без проверяемой идентичности — отказ прогона;
#   6. sidecar однозначно связывается с результатом прогона
#      (engine_report.run_id + engine_report.report_sha256 отчёта).
#
# Формат — canonical JSON (sort_keys, компактные разделители, ASCII,
# NaN/Infinity запрещены): та же канонизация, что в принятых Stage E/G
# (historical_engine.models.canonical_json — переиспользуется БЕЗ
# дублирования).
#
# Сопоставимость (ТЗ §7): два результата сопоставимы только при
# совпадении data_sha256, strategy_config_hash, engine_config_sha256
# и календарной идентичности — все четыре значения в identity core.
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

from __future__ import annotations

import datetime
import os
import tempfile
from typing import Any, Dict, Mapping

from historical_engine.models import canonical_json, sha256_hex

from .validation import ResearchSidecarError, require_str

# Версия схемы identity sidecar.
RESEARCH_RUN_IDENTITY_SCHEMA_VERSION = "research_run_identity_v1"

# Sidecar-файл: <run_id>.sidecar.json
SIDECAR_SUFFIX = ".sidecar.json"


def _clean(value: Any) -> Any:
    """Нормализация значений для canonical JSON (строки/числа/None)."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def build_identity_core(*,
                        spec_fingerprint: str,
                        engine_profile_id: str,
                        engine_profile_version: str,
                        engine_profile_hash: str,
                        resolved_config_hash: str,
                        engine_config_sha256: str,
                        legacy_entry_profile: str,
                        strategy_id: str,
                        strategy_version: str,
                        strategy_config_hash: str,
                        figi: str,
                        ticker: str,
                        initial_cash: float,
                        lot_size: int,
                        contract_multiplier: float,
                        data_sha256: str,
                        data_source_id: str,
                        candle_count: int,
                        calendar: Mapping[str, Any],
                        adapter_version: str,
                        stage_anchors: Mapping[str, str]) -> Dict[str, Any]:
    """Identity-ЯДРО: детерминированная часть sidecar (ТЗ §7 правило 1).

    Содержит ВСЕ хеши, от которых зависит сопоставимость прогонов:
    engine_config_sha256, strategy_config_hash, data_sha256,
    календарную идентичность и отпечаток spec. Времени/окружения НЕТ
    (ТЗ §7 правило 3).
    """
    core: Dict[str, Any] = {
        "schema_version": RESEARCH_RUN_IDENTITY_SCHEMA_VERSION,
        "spec_fingerprint": require_str(spec_fingerprint,
                                        "spec_fingerprint", max_len=64),
        "engine_profile_id": engine_profile_id,
        "engine_profile_version": engine_profile_version,
        "engine_profile_hash": engine_profile_hash,
        "resolved_config_hash": resolved_config_hash,
        "engine_config_sha256": engine_config_sha256,
        "legacy_entry_profile": legacy_entry_profile,
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
        "strategy_config_hash": strategy_config_hash,
        "figi": figi,
        "ticker": ticker,
        "initial_cash": repr(float(initial_cash)),
        "lot_size": lot_size,
        "contract_multiplier": repr(float(contract_multiplier)),
        "data_sha256": data_sha256,
        "data_source_id": data_source_id,
        "candle_count": int(candle_count),
        "calendar": {
            "mode": _clean(calendar.get("mode")),
            "sha256": _clean(calendar.get("sha256")),
            "coverage_start_date": _clean(calendar.get("coverage_start_date")),
            "coverage_end_date": _clean(calendar.get("coverage_end_date")),
            "session_count": _clean(calendar.get("session_count")),
        },
        "adapter_version": adapter_version,
        "stage_anchors": {str(k): _clean(v)
                          for k, v in stage_anchors.items()},
    }
    # Собственный отпечаток ядра — канонический JSON без времени.
    core["identity_core_sha256"] = sha256_hex(canonical_json(core))
    return core


def build_run_id(identity_core: Mapping[str, Any], *,
                 created_at_utc: str) -> str:
    """run_id экземпляра прогона (ТЗ §7 правило 2).

    run_id = "RR-" + метка времени + 16 hex identity-ядра. Между
    запусками различается за счёт времени; хеши КОНФИГУРАЦИЙ от run_id
    не зависят (run_id в identity core НЕ входит).
    """
    short = str(identity_core["identity_core_sha256"])[:16]
    stamp = created_at_utc.replace("+00:00", "Z") \
        .replace("-", "").replace(":", "").replace(".", "_")
    return f"RR-{stamp}-{short}"


def build_sidecar(*,
                  identity_core: Mapping[str, Any],
                  run_id: str,
                  created_at_utc: str,
                  python_version: str,
                  engine_report_run_id: str,
                  report_sha256: str,
                  segment_label: str,
                  engine_version: str) -> Dict[str, Any]:
    """Полный sidecar: identity core + метаданные экземпляра + связь
    с результатом прогона (ТЗ §7 правило 6)."""
    sidecar: Dict[str, Any] = dict(identity_core)
    sidecar["run_id"] = run_id
    sidecar["created_at_utc"] = created_at_utc
    sidecar["python_version"] = python_version
    sidecar["engine_report"] = {
        "report_schema": "samsung_v4_stage_e_report_v1",
        "engine_version": engine_version,
        "engine_report_run_id": engine_report_run_id,
        "report_sha256": report_sha256,
        "segment_label": segment_label,
    }
    return sidecar


def sidecar_sha256(sidecar: Mapping[str, Any]) -> str:
    """SHA-256 canonical JSON текста sidecar (для журналов харнеса)."""
    return sha256_hex(canonical_json(sidecar))


def write_sidecar(sidecar: Mapping[str, Any], sidecar_dir: str) -> str:
    """Атомарная запись sidecar (canonical JSON) в СУЩЕСТВУЮЩИЙ каталог.

    Fail-closed (ТЗ §7):
      * каталог обязан существовать и быть каталогом (никакой тихой
        автосозданной структуры);
      * перезапись существующего sidecar ЗАПРЕЩЕНА (run_id коллизия —
        ошибка, а не тихая замена);
      * запись атомарна: временный файл в том же каталоге + os.replace.
    Возвращает путь к sidecar.
    """
    if not isinstance(sidecar_dir, str) or not sidecar_dir.strip():
        raise ResearchSidecarError(
            "sidecar_dir: непустой путь к существующему каталогу "
            "требуется")
    if not os.path.isdir(sidecar_dir):
        raise ResearchSidecarError(
            f"sidecar_dir {sidecar_dir!r} не существует или не каталог "
            "(fail-closed: sidecar не создаётся в тишине)")
    run_id = sidecar.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise ResearchSidecarError(
            "sidecar.run_id отсутствует — запись невозможна")
    target = os.path.join(sidecar_dir, f"{run_id}{SIDECAR_SUFFIX}")
    if os.path.exists(target):
        raise ResearchSidecarError(
            f"sidecar {target!r} уже существует (перезапись запрещена: "
            "run_id коллизия не может быть скрыта)")
    text = canonical_json(sidecar) + "\n"
    fd, tmp_path = tempfile.mkstemp(
        prefix=f".{run_id}.", suffix=".tmp", dir=sidecar_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except OSError as exc:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass
        raise ResearchSidecarError(
            f"запись sidecar {target!r} не удалась: {exc}") from exc
    return target


def now_utc_iso() -> str:
    """Текущий момент UTC (ISO-8601) — ТОЛЬКО метаданные sidecar,
    в хеши конфигураций не входит (ТЗ §7 правило 3)."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

# research/__init__.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.2.
# RESEARCH RUN ADAPTER & HISTORICAL PIPELINE INTEGRATION.
#
# Отдельный пакет слоя исторического исследования (ВАРИАНТ B из
# Stage G.1): ResearchRunSpec + Research Run Adapter + identity sidecar.
#
# Назначение (ТЗ Stage G.2 §1): минимальный, воспроизводимый и
# проверяемый механизм запуска исторического исследования, объединяющий
# ПРИНЯТЫЕ Stage A (профили входа), Stage G (профили параметров
# движка) и Stage E/E.1 (BacktestEngine) БЕЗ изменения хотя бы одного
# принятого файла и БЕЗ копирования их реализаций.
#
# Публичный API:
#   * ResearchRunSpec            — единый объект описания прогона;
#   * run_research(spec, feed, *, sidecar_dir, registry=None)
#                                — полный прогон + identity sidecar;
#   * ResearchRunResult          — отчёт движка + run_id + sidecar;
#   * ADAPTER_VERSION / STAGE_ANCHORS;
#   * ResearchError и подклассы  — fail-closed исключения слоя.
#
# ЖЁСТКИЕ ОГРАНИЧЕНИЯ (ТЗ §3):
#   READ ONLY BASELINE; RESEARCH ONLY; VIRTUAL EXECUTION ONLY;
#   NO LIVE ORDERS; NO REAL MONEY; NO BROKER CONNECTIONS;
#   NO NETWORK REQUESTS; NO HISTORICAL DATA DOWNLOADS;
#   NO STRATEGY OPTIMIZATION / GRID SEARCH / PARAMETER OPTIMIZATION /
#   THRESHOLD OPTIMIZATION; NO NEW ENTRY FILTERS; NO NEW EXIT RULES;
#   NO NEW STRATEGY LOGIC; NO FORCE_TRADE.
#
#   Принятые Stage A-F, Stage G и рабочий candidate не изменяются;
#   интеграции с работающим торговым ботом нет; LIVE/SANDBOX
#   исполнения нет (ТЗ §3, §12).
#
# ADX: поведение ADX hysteresis legacy-стратегии НЕ исправляется
#   (правки Stage A запрещены); аудит — ADX_HYSTERESIS_AUDIT.md.
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

from .run_spec import (
    CALENDAR_MODE_ABSENT,
    CALENDAR_MODE_PRESENT,
    CALENDAR_MODES,
    LEGACY_ENTRY_PROFILES,
    RESEARCH_RUN_SPEC_SCHEMA_VERSION,
    ResearchRunSpec,
)
from .run_adapter import (
    ADAPTER_VERSION,
    STAGE_ANCHORS,
    ResearchRunResult,
    run_research,
)
from .validation import (
    ResearchCompatibilityError,
    ResearchError,
    ResearchSidecarError,
    ResearchSpecError,
)

__all__ = [
    # spec
    "ResearchRunSpec",
    "RESEARCH_RUN_SPEC_SCHEMA_VERSION",
    "LEGACY_ENTRY_PROFILES",
    "CALENDAR_MODE_ABSENT",
    "CALENDAR_MODE_PRESENT",
    "CALENDAR_MODES",
    # adapter
    "run_research",
    "ResearchRunResult",
    "ADAPTER_VERSION",
    "STAGE_ANCHORS",
    # errors
    "ResearchError",
    "ResearchSpecError",
    "ResearchCompatibilityError",
    "ResearchSidecarError",
]

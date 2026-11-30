# active_selection/__init__.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Active Selection (MANUAL): публичный API Stage H.2.

from .model import (
    SELECTION_MODE_MANUAL,
    SELECTION_SCHEMA_VERSION,
    SUPPORTED_SELECTION_MODES,
    ScopeType,
    SelectionRecord,
)
from .log import (
    SelectionLog,
    SelectionLogStore,
    now_utc_iso,
)
from .manager import ActiveSelectionManager

__all__ = [
    "SELECTION_MODE_MANUAL",
    "SELECTION_SCHEMA_VERSION",
    "SUPPORTED_SELECTION_MODES",
    "ScopeType",
    "SelectionRecord",
    "SelectionLog",
    "SelectionLogStore",
    "now_utc_iso",
    "ActiveSelectionManager",
]

# strategy_definitions/__init__.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Definition-слой: публичный API Stage H.2.

from .model import (
    DEFINITION_SCHEMA_VERSION,
    BlockInstance,
    BlockRole,
    ConditionOperator,
    DefinitionDocument,
    MAX_BLOCKS,
    MAX_DEFINITION_PARAMETERS,
    MAX_LOGIC_DEPTH,
    MAX_GROUP_WIDTH,
    MAX_SCORING_GROUPS,
    MAX_LOGIC_ITEMS,
)
from .validate import (
    collect_param_universe,
    collect_required_params,
    stage_a_specs,
    validate_references,
)
from .store import (
    DefinitionStore,
    load_definition_file,
    save_definition,
)

__all__ = [
    "DEFINITION_SCHEMA_VERSION",
    "BlockInstance",
    "BlockRole",
    "ConditionOperator",
    "DefinitionDocument",
    "MAX_BLOCKS",
    "MAX_DEFINITION_PARAMETERS",
    "MAX_LOGIC_DEPTH",
    "MAX_GROUP_WIDTH",
    "MAX_SCORING_GROUPS",
    "MAX_LOGIC_ITEMS",
    "collect_param_universe",
    "collect_required_params",
    "stage_a_specs",
    "validate_references",
    "DefinitionStore",
    "load_definition_file",
    "save_definition",
]

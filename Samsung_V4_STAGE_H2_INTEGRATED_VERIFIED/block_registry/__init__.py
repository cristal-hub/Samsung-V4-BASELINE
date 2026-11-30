# block_registry/__init__.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE H.2.
# Реестр блоков: публичный API Stage H.2.

from .model import (
    BLOCK_CONTRACT_VERSION,
    BLOCK_CATALOG_SCHEMA_VERSION,
    BlockFamily,
    BlockRegistration,
    BlockStatus,
    EngineEndorsement,
    status_rank,
)
from .registry import BlockRegistry
from .catalog import (
    INITIAL_CATALOG_FILENAME,
    catalog_sha256_of,
    initial_catalog_mapping,
    initial_catalog_sha256,
    load_catalog_document,
    load_catalog_into_registry,
    register_initial_catalog,
)

__all__ = [
    "BLOCK_CONTRACT_VERSION",
    "BLOCK_CATALOG_SCHEMA_VERSION",
    "BlockFamily",
    "BlockRegistration",
    "BlockStatus",
    "EngineEndorsement",
    "status_rank",
    "BlockRegistry",
    "INITIAL_CATALOG_FILENAME",
    "catalog_sha256_of",
    "initial_catalog_mapping",
    "initial_catalog_sha256",
    "load_catalog_document",
    "load_catalog_into_registry",
    "register_initial_catalog",
]

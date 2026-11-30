# tests/h21_golden.py
# SAMSUNG V4 — STAGE H.2.1. Золотые якоря хешей (детерминизм).
#
# КОНСТАНТЫ вычислены на НЕИЗМЕНЁННОМ коде H.2 (коммит 173a8f81)
# командой (Python 3.12.16):
#   sys.path.insert(0, <H.2 root>); sys.path.insert(0, <H.2 root>/tests)
#   from block_registry import BlockRegistry, register_initial_catalog
#   from strategy_definitions import DefinitionDocument
#   from parameter_profiles import ParameterProfile
#   from parameter_profiles.validate import profile_hash_of, validate_profile
#   from strategy_passports.builder import build_passport
#   from conftest import CANONICAL_DEFINITION, CANONICAL_PARAMS
#   registry = BlockRegistry(); register_initial_catalog(registry)
#   definition = DefinitionDocument.from_mapping(CANONICAL_DEFINITION)
#   definition.definition_sha256()                 -> DEFINITION_SHA256
#   build_passport(definition, registry).passport_sha256 -> PASSPORT_SHA256
#   ParameterProfile.from_mapping(make_profile_mapping()) ->
#       profile_hash_of(profile)                   -> PROFILE_HASH
#       validate_profile(profile, definition, registry).config_hash
#                                                  -> CONFIG_HASH
#   registry.catalog_sha256()                      -> CATALOG_SHA256
#
# НАЗНАЧЕНИЕ: доказать, что исправления глубокой иммутабельности H.2.1
# НЕ изменили ни один байт канонической сериализации и ни один хеш.

DEFINITION_SHA256_GOLDEN = (
    "a826eba6fd8330b5ab080b0efed6587e876be48d0ae767807be84528a19df59b")
PASSPORT_SHA256_GOLDEN = (
    "dcffb4b63ab7ff543e1bab34d5c15c9039a26812cb93bcebccbbc16db9465357")
PROFILE_HASH_GOLDEN = (
    "8e1f53efb814b37b416b89c131fa23eb55af49fdcfb2ed87307f11b235f83afc")
CONFIG_HASH_GOLDEN = (
    "e1eb7f6a3415352c7ab195f94953580fd41c0d5fddaf09680e2873c7bafbb606")
CATALOG_SHA256_GOLDEN = (
    "39bc800aed4013db39517ca56e04cdd2cd204963c762b5d5233f9065308a6fdc")

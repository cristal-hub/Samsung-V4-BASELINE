# tests/h211_golden.py
# SAMSUNG V4 — STAGE H.2.1.1. Золотые якоря хешей (детерминизм H.2).
#
# КОНСТАНТЫ вычислены на НЕИЗМЕНЁННОМ коде H.2 (коммит 173a8f81)
# (происхождение — tests/h21_golden.py поставки H.2.1, см. §6 ТЗ
# H.2.1.1: «Проверку золотых SHA-якорей H.2»). Назначение здесь:
# доказать, что исправление blocks (H.2.1.1) НЕ изменило ни один байт
# канонической сериализации и ни один хеш идентичности H.2.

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

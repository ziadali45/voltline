"""Electrical specs: portable appliance testing.

Portable appliances are tested annually; failed items
are withdrawn from service.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

APPLIANCE_KINDS = ("kettle", "heater", "drill", "extension_lead", "charger_tester")
APPLIANCE_STATUSES = ("in_service", "failed", "withdrawn")
TEST_RESULTS = ("pass", "fail")

APPLIANCE = entity(
    "appliance",
    "appliances",
    "A portable electrical appliance.",
    ref_to("site"),
    text("label", required=True, max_length=200),
    enum("kind", APPLIANCE_KINDS, required=True, indexed=True),
    status(APPLIANCE_STATUSES, "in_service"),
    day("next_test_on", required=True, indexed=True),
)

APPLIANCE_TEST = entity(
    "appliance_test",
    "appliance_tests",
    "A portable appliance test.",
    ref_to("appliance"),
    enum("result", TEST_RESULTS, required=True),
    text("tester", required=True, max_length=200),
    day("tested_on", required=True, indexed=True),
)

ELECTRICAL_ENTITIES = (APPLIANCE, APPLIANCE_TEST)

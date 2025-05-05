"""Battery passport specs: passports, health tests, repurposing.

Each traction battery carries a passport from manufacture;
health tests record state of health over its life, and when
health falls below vehicle grade the battery is repurposed to
stationary storage or recycling with its history intact.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, mwh, ref_to, status, text

PASSPORT_STATUSES = ("in_vehicle", "removed", "repurposed", "recycled")
TEST_STATUSES = ("recorded", "superseded")
REPURPOSE_STATUSES = ("assigned", "completed", "cancelled")
CHEMISTRIES = ("nmc", "lfp", "nca", "lto")
DESTINATIONS = ("stationary_storage", "second_vehicle", "recycling")

BATTERY_PASSPORT = entity(
    "battery_passport", "battery_passports",
    "A traction battery's passport and current health grade.",
    ref_to("vehicle", required=False),
    status(PASSPORT_STATUSES, "in_vehicle"),
    text("serial", required=True, unique=True, max_length=60),
    enum("chemistry", CHEMISTRIES, required=True, indexed=True),
    mwh("capacity_mwh", required=True, minimum=1),
    day("manufactured_on", required=True),
    integer("soh_permille", default=1000, minimum=0, maximum=1000,
            protected=True),
    integer("cycle_count", default=0, minimum=0, protected=True))

BATTERY_HEALTH_TEST = entity(
    "battery_health_test", "battery_health_tests",
    "One measured state-of-health test for a battery.",
    ref_to("battery_passport"), status(TEST_STATUSES, "recorded"),
    day("tested_on", required=True, indexed=True),
    integer("soh_permille", required=True, minimum=0, maximum=1000),
    integer("cycle_count", required=True, minimum=0),
    text("tester", required=True, max_length=120))

BATTERY_REPURPOSE = entity(
    "battery_repurpose", "battery_repurposes",
    "Assignment of a removed battery to its next use.",
    ref_to("battery_passport"), status(REPURPOSE_STATUSES, "assigned"),
    enum("destination", DESTINATIONS, required=True, indexed=True),
    text("recipient", required=True, max_length=160),
    day("assigned_on", required=True, indexed=True),
    day("completed_on", protected=True))

BATTERY_ENTITIES = (BATTERY_PASSPORT, BATTERY_HEALTH_TEST,
                    BATTERY_REPURPOSE)

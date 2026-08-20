"""Depot specs: bays, movements, washes and fuel logs.

Fleet vehicles overnight at depots; bays are allocated,
movements logged, washes scheduled and fuel tracked.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

BAY_KINDS = ("charging", "parking", "wash", "maintenance")
BAY_STATUSES = ("free", "occupied", "out_of_service")
MOVEMENT_KINDS = ("arrival", "departure", "internal")
WASH_KINDS = ("exterior", "interior", "full")
WASH_STATUSES = ("booked", "done", "cancelled")

DEPOT_BAY = entity(
    "depot_bay",
    "depot_bays",
    "A depot bay.",
    ref_to("site"),
    text("bay_code", required=True, max_length=50, indexed=True),
    enum("kind", BAY_KINDS, required=True, indexed=True),
    status(BAY_STATUSES, "free"),
)

VEHICLE_MOVEMENT = entity(
    "vehicle_movement",
    "vehicle_movements",
    "A fleet vehicle movement at a depot.",
    ref_to("site"),
    text("registration", required=True, max_length=50, indexed=True),
    enum("kind", MOVEMENT_KINDS, required=True, indexed=True),
    day("moved_on", required=True, indexed=True),
    integer("odometer_km", required=True, minimum=0),
)

VEHICLE_WASH = entity(
    "vehicle_wash",
    "vehicle_washes",
    "A booked vehicle wash.",
    text("registration", required=True, max_length=50, indexed=True),
    enum("kind", WASH_KINDS, required=True),
    status(WASH_STATUSES, "booked"),
    day("booked_on", required=True, indexed=True),
    cents("cost_cents", default=0, minimum=0, protected=True),
)

FUEL_LOG = entity(
    "fuel_log",
    "fuel_logs",
    "A fuel purchase for a vehicle.",
    text("registration", required=True, max_length=50, indexed=True),
    integer("litres", required=True, minimum=1),
    cents("cost_cents", required=True, minimum=0),
    day("fuelled_on", required=True, indexed=True),
)

DEPOT_ENTITIES = (DEPOT_BAY, VEHICLE_MOVEMENT, VEHICLE_WASH, FUEL_LOG)

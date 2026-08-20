"""Cable specs: charging cables and inspections.

Tethered charging cables are inspected for damage;
failed cables are replaced by connector type.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

CONNECTOR_KINDS = ("ccs", "chademo", "type2", "type1")
CABLE_STATUSES = ("in_service", "damaged", "replaced")
INSPECTION_RESULTS = ("pass", "wear", "fail")

CHARGING_CABLE = entity(
    "charging_cable",
    "charging_cables",
    "A tethered cable.",
    ref_to("charge_point"),
    enum("connector", CONNECTOR_KINDS, required=True, indexed=True),
    status(CABLE_STATUSES, "in_service"),
    integer("length_m", required=True, minimum=1),
    day("installed_on", required=True),
    day("next_inspection_on", required=True, indexed=True),
)

CABLE_INSPECTION = entity(
    "cable_inspection",
    "cable_inspections",
    "A cable inspection.",
    ref_to("charging_cable"),
    enum("result", INSPECTION_RESULTS, required=True),
    text("inspector", required=True, max_length=200),
    day("inspected_on", required=True, indexed=True),
    cents("replacement_cost_cents", default=0, minimum=0),
)

CABLES_ENTITIES = (CHARGING_CABLE, CABLE_INSPECTION)

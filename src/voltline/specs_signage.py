"""Signage specs: signs, inspections and brand standards.

Drivers find chargers by signs. Each sign is inspected against
the brand standard, defects raise remediation, and compliance
is reported per site.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

SIGN_STATUSES = ("planned", "installed", "damaged", "removed")
SIGN_KINDS = ("totem", "bay_marking", "directional", "tariff_board", "safety")
INSPECTION_STATUSES = ("passed", "failed")
REMEDIATION_STATUSES = ("open", "done", "cancelled")

SITE_SIGN = entity(
    "site_sign",
    "site_signs",
    "One sign installed at a site.",
    ref_to("site"),
    status(SIGN_STATUSES, "planned"),
    enum("kind", SIGN_KINDS, required=True, indexed=True),
    text("location", required=True, max_length=200),
    day("installed_on", protected=True),
    day("last_inspected_on", protected=True),
)

SIGN_INSPECTION = entity(
    "sign_inspection",
    "sign_inspections",
    "One inspection of a sign against the standard.",
    ref_to("site_sign"),
    status(INSPECTION_STATUSES, "passed"),
    day("inspected_on", required=True, indexed=True),
    text("inspector", required=True, max_length=120),
    integer("score", required=True, minimum=0, maximum=100),
    text("defects", max_length=500),
)

SIGN_REMEDIATION = entity(
    "sign_remediation",
    "sign_remediations",
    "Work to fix a failed sign inspection.",
    ref_to("sign_inspection"),
    status(REMEDIATION_STATUSES, "open"),
    text("description", required=True, max_length=500),
    day("due_on", required=True, indexed=True),
    day("done_on", protected=True),
)

SIGNAGE_ENTITIES = (SITE_SIGN, SIGN_INSPECTION, SIGN_REMEDIATION)

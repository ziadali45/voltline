"""Uniform specs: PPE items, issues and inspections.

Technicians are issued PPE and uniform; items are inspected
and replaced when worn or expired.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

ITEM_KINDS = ("helmet", "gloves", "boots", "jacket", "hi_vis", "eye_protection")
ISSUE_STATUSES = ("issued", "returned", "lost", "replaced")
INSPECTION_STATUSES = ("passed", "failed")

PPE_ITEM = entity(
    "ppe_item",
    "ppe_items",
    "A type of protective equipment held in stock.",
    enum("kind", ITEM_KINDS, required=True, indexed=True),
    text("size", required=True, max_length=32),
    integer("stock", default=0, minimum=0, protected=True),
    day("expires_on", indexed=True),
)

PPE_ISSUE = entity(
    "ppe_issue",
    "ppe_issues",
    "PPE issued to a staff member.",
    ref_to("ppe_item"),
    status(ISSUE_STATUSES, "issued"),
    text("staff_name", required=True, max_length=120, indexed=True),
    day("issued_on", required=True, indexed=True),
    day("returned_on", protected=True),
)

PPE_INSPECTION = entity(
    "ppe_inspection",
    "ppe_inspections",
    "An inspection of issued PPE.",
    ref_to("ppe_issue"),
    status(INSPECTION_STATUSES, "passed"),
    text("inspector", required=True, max_length=120),
    day("inspected_on", required=True, indexed=True),
    text("notes", max_length=500),
)

UNIFORM_ENTITIES = (PPE_ITEM, PPE_ISSUE, PPE_INSPECTION)

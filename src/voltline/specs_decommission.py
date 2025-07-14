"""Decommission specs: site closure, asset removal, restoration.

End-of-life sites are decommissioned in stages: chargers
removed, ground restored, landlord sign-off recorded.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

PROJECT_STATUSES = ("planned", "in_progress", "restored",
                    "signed_off", "cancelled")
REMOVAL_STATUSES = ("pending", "removed", "disposed")
DISPOSAL_ROUTES = ("reuse", "recycle", "scrap", "return_to_owner")

DECOMMISSION_PROJECT = entity(
    "decommission_project", "decommission_projects",
    "A site decommissioning project.",
    ref_to("site"), status(PROJECT_STATUSES, "planned"),
    text("reason", required=True, max_length=500),
    day("starts_on", required=True, indexed=True),
    cents("budget_cents", default=0, minimum=0),
    cents("spent_cents", default=0, minimum=0, protected=True),
    day("signed_off_on", protected=True))

ASSET_REMOVAL = entity(
    "asset_removal", "asset_removals",
    "Removal and disposal of one asset.",
    ref_to("decommission_project"),
    status(REMOVAL_STATUSES, "pending"),
    text("asset_label", required=True, max_length=200),
    enum("disposal", DISPOSAL_ROUTES, required=True, indexed=True),
    cents("proceeds_cents", default=0, minimum=0, protected=True),
    day("removed_on", protected=True))

SITE_RESTORATION = entity(
    "site_restoration", "site_restorations",
    "Ground restoration record for a decommissioned site.",
    ref_to("decommission_project"),
    text("works", required=True, max_length=1000),
    cents("cost_cents", required=True, minimum=0),
    day("completed_on", required=True, indexed=True),
    text("inspector", required=True, max_length=120))

DECOMMISSION_ENTITIES = (DECOMMISSION_PROJECT, ASSET_REMOVAL,
                         SITE_RESTORATION)

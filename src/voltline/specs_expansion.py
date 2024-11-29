"""Capacity expansion specs: projects and their milestones.

Adding chargers is a capital project, not a purchase order:
grid connection, civils, hardware and energisation each gate
the next, and the site's contracted capacity only rises when
the project completes. Budget lines track committed versus
spent so an overrun surfaces at milestone time, not at audit.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

PROJECT_STATUSES = ("proposed", "approved", "in_progress", "completed",
                    "cancelled")
MILESTONE_KINDS = ("grid_connection", "civils", "hardware_delivery",
                   "installation", "energisation", "sign_off")
MILESTONE_STATUSES = ("pending", "in_progress", "done", "blocked")
BUDGET_CATEGORIES = ("grid", "civils", "hardware", "labour", "fees", "other")

EXPANSION_PROJECT = entity(
    "expansion_project", "expansion_projects",
    "A project adding charging capacity at a site.",
    ref_to("site"),
    text("name", required=True, max_length=200),
    status(PROJECT_STATUSES, "proposed"),
    integer("additional_charge_points", required=True, minimum=1, maximum=500),
    integer("additional_capacity_kw", required=True, minimum=1,
            maximum=100_000),
    cents("budget_cents", required=True, minimum=0),
    day("target_on", required=True, indexed=True),
    text("business_case", required=True, max_length=2000),
    text("approved_by", max_length=120, protected=True),
    day("approved_on", protected=True),
    day("completed_on", protected=True),
    text("cancelled_reason", max_length=500, protected=True))

EXPANSION_MILESTONE = entity(
    "expansion_milestone", "expansion_milestones",
    "One gated stage of an expansion project.",
    ref_to("expansion_project"),
    enum("kind", MILESTONE_KINDS, required=True, indexed=True),
    status(MILESTONE_STATUSES, "pending"),
    day("due_on", required=True, indexed=True),
    day("done_on", protected=True),
    text("owner", required=True, max_length=120),
    text("blocked_reason", max_length=500, protected=True),
    unique_together=(("expansion_project_id", "kind"),))

EXPANSION_BUDGET_LINE = entity(
    "expansion_budget_line", "expansion_budget_lines",
    "Committed and spent money against one budget category.",
    ref_to("expansion_project"),
    enum("category", BUDGET_CATEGORIES, required=True, indexed=True),
    cents("budgeted_cents", required=True, minimum=0),
    cents("committed_cents", default=0, minimum=0, protected=True),
    cents("spent_cents", default=0, minimum=0, protected=True),
    text("notes", max_length=500),
    unique_together=(("expansion_project_id", "category"),))

EXPANSION_ENTITIES = (EXPANSION_PROJECT, EXPANSION_MILESTONE,
                      EXPANSION_BUDGET_LINE)

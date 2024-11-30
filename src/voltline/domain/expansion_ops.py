"""Expansion operations: approval, milestone gates, budget control.

Milestones complete in kind order — energisation before the
grid connection exists is how sites burn money standing
idle. Spending cannot exceed committed, committed cannot
exceed budgeted without a recorded overrun approval, and
completion is the moment the site's grid capacity rises,
applied in the same transaction.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_expansion import BUDGET_CATEGORIES, MILESTONE_KINDS
from voltline.store import Record, transaction

_ORDER = {kind: index for index, kind in enumerate(MILESTONE_KINDS)}


def propose_project(conn: sqlite3.Connection, *, actor: str, site_id: int,
                    name: str, additional_charge_points: int,
                    additional_capacity_kw: int, budget_cents: int,
                    target_on: date, business_case: str) -> Record:
    """Propose an expansion with its business case stated up front."""
    name = require_text(name, "a project needs its name", code="blank_name")
    business_case = require_text(business_case,
                                 "an expansion states its business case",
                                 code="blank_business_case")
    if additional_charge_points < 1 or additional_capacity_kw < 1:
        raise ValidationError("an expansion adds charge points and capacity",
                              code="empty_expansion")
    if budget_cents < 0:
        raise ValidationError("budget must not be negative", code="bad_budget")
    with transaction(conn):
        load(conn, "site", site_id)
        open_project = conn.execute(
            "SELECT id FROM expansion_projects WHERE site_id = ?"
            " AND status IN ('proposed', 'approved', 'in_progress')",
            (site_id,)).fetchone()
        if open_project is not None:
            raise StateError(f"site {site_id} already has open expansion "
                             f"project {open_project['id']}; finish or cancel "
                             "it before proposing another",
                             code="project_already_open")
        return insert(conn, "expansion_project", actor, site_id=site_id,
                      name=name, status="proposed",
                      additional_charge_points=additional_charge_points,
                      additional_capacity_kw=additional_capacity_kw,
                      budget_cents=budget_cents,
                      target_on=target_on.isoformat(),
                      business_case=business_case)


def approve_project(conn: sqlite3.Connection, project_id: int, *, actor: str,
                    approved_by: str, approved_on: date) -> Record:
    """Approve a proposed project and seed its milestone gates."""
    approved_by = require_text(approved_by, "approval names its approver",
                               code="blank_approver")
    with transaction(conn):
        project = load(conn, "expansion_project", project_id)
        if as_str(project, "status") != "proposed":
            raise StateError(f"project {project_id} is {project['status']}, "
                             "not proposed", code="project_not_proposed")
        budget_total = conn.execute(
            "SELECT COALESCE(SUM(budgeted_cents), 0) AS n"
            " FROM expansion_budget_lines WHERE expansion_project_id = ?",
            (project_id,)).fetchone()
        if int(budget_total["n"]) > as_int(project, "budget_cents"):
            raise StateError(
                f"budget lines total {budget_total['n']} cents against a "
                f"project budget of {project['budget_cents']}; reconcile "
                "before approval", code="budget_lines_exceed")
        return apply(conn, "expansion_project", project_id, actor,
                     status="approved", approved_by=approved_by,
                     approved_on=approved_on.isoformat())


def add_milestone(conn: sqlite3.Connection, project_id: int, *, actor: str,
                  kind: str, due_on: date, owner: str) -> Record:
    """Add one milestone gate to an approved or running project."""
    owner = require_text(owner, "a milestone needs its owner",
                         code="blank_owner")
    if kind not in MILESTONE_KINDS:
        raise ValidationError(f"unknown milestone kind {kind!r}",
                              code="bad_milestone_kind")
    with transaction(conn):
        project = load(conn, "expansion_project", project_id)
        if as_str(project, "status") not in ("approved", "in_progress"):
            raise StateError(f"project {project_id} is {project['status']}; "
                             "milestones follow approval",
                             code="project_not_approved")
        existing = conn.execute(
            "SELECT id FROM expansion_milestones"
            " WHERE expansion_project_id = ? AND kind = ?",
            (project_id, kind)).fetchone()
        if existing is not None:
            raise StateError(f"project {project_id} already has a {kind} "
                             f"milestone {existing['id']}",
                             code="milestone_exists")
        return insert(conn, "expansion_milestone", actor,
                      expansion_project_id=project_id, kind=kind,
                      status="pending", due_on=due_on.isoformat(), owner=owner)


def _milestones(conn: sqlite3.Connection, project_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM expansion_milestones WHERE expansion_project_id = ?",
        (project_id,)).fetchall()


def complete_milestone(conn: sqlite3.Connection, milestone_id: int, *,
                       actor: str, done_on: date) -> Record:
    """Complete a milestone once every earlier gate is done."""
    with transaction(conn):
        milestone = load(conn, "expansion_milestone", milestone_id)
        if as_str(milestone, "status") not in ("pending", "in_progress",
                                               "blocked"):
            raise StateError(f"milestone {milestone_id} is "
                             f"{milestone['status']}; only open gates complete",
                             code="milestone_not_open")
        project_id = as_int(milestone, "expansion_project_id")
        earlier = [row for row in _milestones(conn, project_id)
                   if _ORDER[str(row["kind"])] < _ORDER[as_str(milestone, "kind")]
                   and row["status"] != "done"]
        if earlier:
            names = ", ".join(str(row["kind"]) for row in earlier)
            raise StateError(f"{milestone['kind']} cannot complete before "
                             f"{names}", code="milestone_out_of_order")
        updated = apply(conn, "expansion_milestone", milestone_id, actor,
                        status="done", done_on=done_on.isoformat(),
                        blocked_reason=None)
        project = load(conn, "expansion_project", project_id)
        if as_str(project, "status") == "approved":
            apply(conn, "expansion_project", project_id, actor,
                  status="in_progress")
        return updated


def block_milestone(conn: sqlite3.Connection, milestone_id: int, *,
                    actor: str, reason: str) -> Record:
    """Mark a milestone blocked with the reason named."""
    reason = require_text(reason, "a blocked milestone names its blocker",
                          code="blank_blocker")
    with transaction(conn):
        milestone = load(conn, "expansion_milestone", milestone_id)
        if as_str(milestone, "status") not in ("pending", "in_progress"):
            raise StateError(f"milestone {milestone_id} is "
                             f"{milestone['status']}; only open gates block",
                             code="milestone_not_open")
        return apply(conn, "expansion_milestone", milestone_id, actor,
                     status="blocked", blocked_reason=reason)


def set_budget_line(conn: sqlite3.Connection, project_id: int, *, actor: str,
                    category: str, budgeted_cents: int,
                    notes: str | None = None) -> Record:
    """Set one category budget; lines may not exceed the project budget."""
    if category not in BUDGET_CATEGORIES:
        raise ValidationError(f"unknown budget category {category!r}",
                              code="bad_budget_category")
    if budgeted_cents < 0:
        raise ValidationError("budgeted amount must not be negative",
                              code="bad_budget")
    with transaction(conn):
        project = load(conn, "expansion_project", project_id)
        if as_str(project, "status") in ("completed", "cancelled"):
            raise StateError(f"project {project_id} is {project['status']}; "
                             "its budget is closed", code="project_closed")
        existing = conn.execute(
            "SELECT * FROM expansion_budget_lines"
            " WHERE expansion_project_id = ? AND category = ?",
            (project_id, category)).fetchone()
        others = conn.execute(
            "SELECT COALESCE(SUM(budgeted_cents), 0) AS n"
            " FROM expansion_budget_lines WHERE expansion_project_id = ?"
            " AND category != ?", (project_id, category)).fetchone()
        if int(others["n"]) + budgeted_cents > as_int(project, "budget_cents"):
            raise StateError(
                f"budget lines would total {int(others['n']) + budgeted_cents} "
                f"cents against a project budget of {project['budget_cents']}",
                code="budget_lines_exceed")
        if existing is not None:
            if budgeted_cents < int(existing["committed_cents"]):
                raise StateError(
                    f"{category} already committed "
                    f"{existing['committed_cents']} cents; budget cannot drop "
                    "below commitment", code="budget_below_committed")
            return apply(conn, "expansion_budget_line", int(existing["id"]),
                         actor, budgeted_cents=budgeted_cents, notes=notes)
        return insert(conn, "expansion_budget_line", actor,
                      expansion_project_id=project_id, category=category,
                      budgeted_cents=budgeted_cents, committed_cents=0,
                      spent_cents=0, notes=notes)


def _budget_line(conn: sqlite3.Connection, project_id: int,
                 category: str) -> Record:
    row = conn.execute(
        "SELECT id FROM expansion_budget_lines"
        " WHERE expansion_project_id = ? AND category = ?",
        (project_id, category)).fetchone()
    if row is None:
        raise StateError(f"project {project_id} has no {category} budget line",
                         code="budget_line_missing")
    return load(conn, "expansion_budget_line", int(row["id"]))


def commit_spend(conn: sqlite3.Connection, project_id: int, *, actor: str,
                 category: str, amount_cents: int) -> Record:
    """Commit spend against a category, within its budget."""
    if amount_cents <= 0:
        raise ValidationError("committed amount must be positive",
                              code="bad_amount")
    with transaction(conn):
        line = _budget_line(conn, project_id, category)
        committed = as_int(line, "committed_cents") + amount_cents
        if committed > as_int(line, "budgeted_cents"):
            raise StateError(
                f"{category} commitment would reach {committed} cents "
                f"against a budget of {line['budgeted_cents']}; raise the "
                "budget line first so the overrun is approved, not absorbed",
                code="commitment_exceeds_budget")
        return apply(conn, "expansion_budget_line", as_int(line, "id"), actor,
                     committed_cents=committed)


def record_spend(conn: sqlite3.Connection, project_id: int, *, actor: str,
                 category: str, amount_cents: int) -> Record:
    """Record actual spend, never beyond what was committed."""
    if amount_cents <= 0:
        raise ValidationError("spent amount must be positive", code="bad_amount")
    with transaction(conn):
        line = _budget_line(conn, project_id, category)
        spent = as_int(line, "spent_cents") + amount_cents
        if spent > as_int(line, "committed_cents"):
            raise StateError(
                f"{category} spend would reach {spent} cents against "
                f"{line['committed_cents']} committed; commit before "
                "spending", code="spend_exceeds_commitment")
        return apply(conn, "expansion_budget_line", as_int(line, "id"), actor,
                     spent_cents=spent)



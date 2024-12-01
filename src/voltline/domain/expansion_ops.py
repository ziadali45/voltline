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

from voltline.specs_expansion import BUDGET_CATEGORIES, MILESTONE_KINDS

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    count_by,
    insert,
    load,
    permille_of,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import require_period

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


def complete_project(conn: sqlite3.Connection, project_id: int, *,
                     actor: str, completed_on: date) -> Record:
    """Complete the project and raise the site's grid capacity."""
    with transaction(conn):
        project = load(conn, "expansion_project", project_id)
        if as_str(project, "status") not in ("approved", "in_progress"):
            raise StateError(f"project {project_id} is {project['status']}; "
                             "only a live project completes",
                             code="project_not_live")
        milestones = _milestones(conn, project_id)
        kinds_done = {str(row["kind"]) for row in milestones
                      if row["status"] == "done"}
        missing = [kind for kind in MILESTONE_KINDS if kind not in kinds_done]
        if missing:
            raise StateError(f"project {project_id} cannot complete; "
                             f"milestones outstanding: {', '.join(missing)}",
                             code="milestones_outstanding")
        site = load(conn, "site", as_int(project, "site_id"))
        new_capacity = as_int(site, "grid_capacity_kw") \
            + as_int(project, "additional_capacity_kw")
        apply(conn, "site", as_int(site, "id"), actor,
              grid_capacity_kw=new_capacity)
        updated = apply(conn, "expansion_project", project_id, actor,
                        status="completed",
                        completed_on=completed_on.isoformat())
        return {"project": updated, "site_id": as_int(site, "id"),
                "grid_capacity_kw": new_capacity,
                "capacity_added_kw": as_int(project, "additional_capacity_kw")}


def cancel_project(conn: sqlite3.Connection, project_id: int, *, actor: str,
                   reason: str) -> Record:
    """Cancel a project, refusing once money is spent."""
    reason = require_text(reason, "cancelling a project states why",
                          code="blank_cancel_reason")
    with transaction(conn):
        project = load(conn, "expansion_project", project_id)
        if as_str(project, "status") in ("completed", "cancelled"):
            raise StateError(f"project {project_id} is {project['status']}",
                             code="project_closed")
        spent = conn.execute(
            "SELECT COALESCE(SUM(spent_cents), 0) AS n"
            " FROM expansion_budget_lines WHERE expansion_project_id = ?",
            (project_id,)).fetchone()
        if int(spent["n"]):
            raise StateError(f"project {project_id} has spent {spent['n']} "
                             "cents; spent projects close out, not cancel",
                             code="project_has_spend")
        return apply(conn, "expansion_project", project_id, actor,
                     status="cancelled", cancelled_reason=reason)


def project_summary(conn: sqlite3.Connection, project_id: int,
                    today: date) -> Record:
    """One project: milestone gates, budget burn and target slip."""
    project = load(conn, "expansion_project", project_id)
    milestones = sorted(_milestones(conn, project_id),
                        key=lambda row: _ORDER[str(row["kind"])])
    lines = conn.execute(
        "SELECT * FROM expansion_budget_lines WHERE expansion_project_id = ?"
        " ORDER BY category", (project_id,)).fetchall()
    budgeted = sum(int(row["budgeted_cents"]) for row in lines)
    committed = sum(int(row["committed_cents"]) for row in lines)
    spent = sum(int(row["spent_cents"]) for row in lines)
    done = sum(1 for row in milestones if row["status"] == "done")
    return {"project": project,
            "milestones": [{"milestone_id": int(row["id"]),
                            "kind": str(row["kind"]),
                            "status": str(row["status"]),
                            "due_on": str(row["due_on"]),
                            "owner": str(row["owner"]),
                            "days_overdue": max(
                                0, (today - date.fromisoformat(
                                    str(row["due_on"]))).days)
                            if row["status"] != "done" else 0}
                           for row in milestones],
            "milestones_done_permille": permille_of(done, len(milestones))
            if milestones else None,
            "budget": {"budgeted_cents": budgeted,
                       "committed_cents": committed, "spent_cents": spent,
                       "unallocated_cents": as_int(project, "budget_cents")
                       - budgeted,
                       "spent_permille_of_budget": permille_of(
                           spent, as_int(project, "budget_cents"))
                       if as_int(project, "budget_cents") else None},
            "target_slip_days": (today - date.fromisoformat(
                as_str(project, "target_on"))).days
            if as_str(project, "status") not in ("completed", "cancelled")
            else None}


def expansion_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Pipeline and capital committed for projects targeting a period."""
    require_period(start, end)
    projects = conn.execute(
        "SELECT id, status, budget_cents, additional_capacity_kw,"
        " additional_charge_points FROM expansion_projects"
        " WHERE target_on >= ? AND target_on <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    by_status = count_by(row["status"] for row in projects)
    capacity = sum(int(row["additional_capacity_kw"]) for row in projects
                   if row["status"] != "cancelled")
    points = sum(int(row["additional_charge_points"]) for row in projects
                 if row["status"] != "cancelled")
    budget = sum(int(row["budget_cents"]) for row in projects
                 if row["status"] != "cancelled")
    blocked = conn.execute(
        "SELECT COUNT(*) AS n FROM expansion_milestones em"
        " JOIN expansion_projects ep ON ep.id = em.expansion_project_id"
        " WHERE em.status = 'blocked' AND ep.target_on >= ?"
        " AND ep.target_on <= ?",
        (start.isoformat(), end.isoformat())).fetchone()
    return {"period": [start.isoformat(), end.isoformat()],
            "projects": len(projects), "by_status": by_status,
            "capacity_planned_kw": capacity, "charge_points_planned": points,
            "budget_cents": budget,
            "cost_per_kw_cents": budget // capacity if capacity else None,
            "blocked_milestones": int(blocked["n"])}

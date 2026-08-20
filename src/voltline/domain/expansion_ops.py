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
    checked_period,
    grouped_counts,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_choice,
    require_non_negative,
    require_positive_cents,
    require_text,
    rows_sum,
    rows_total,
    totals_of,
)
from voltline.domain.family import (
    load_in_status,
    load_not_status,
    move_record,
    period_trend,
    refuse_when,
    require_row,
)
from voltline.errors import ValidationError
from voltline.queries import child_rows, column_total, find_row, grouped_rows
from voltline.specs_expansion import BUDGET_CATEGORIES, MILESTONE_KINDS
from voltline.store import Record, transaction

_ORDER = {kind: index for index, kind in enumerate(MILESTONE_KINDS)}


def propose_project(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    name: str,
    additional_charge_points: int,
    additional_capacity_kw: int,
    budget_cents: int,
    target_on: date,
    business_case: str,
) -> Record:
    """Propose an expansion with its business case stated up front."""
    name = require_text(name, "a project needs its name", code="blank_name")
    business_case = require_text(
        business_case, "an expansion states its business case", code="blank_business_case"
    )
    if additional_charge_points < 1 or additional_capacity_kw < 1:
        raise ValidationError(
            "an expansion adds charge points and capacity", code="empty_expansion"
        )
    require_non_negative(budget_cents, "budget must not be negative", code="bad_budget")
    with transaction(conn):
        load(conn, "site", site_id)
        refuse_if_exists(
            conn,
            "SELECT id FROM expansion_projects WHERE site_id = ?"
            " AND status IN ('proposed', 'approved', 'in_progress')",
            (site_id,),
            f"site {site_id} already has open expansion project {{id}};"
            " finish or cancel it before proposing another",
            code="project_already_open",
        )
        return insert(
            conn,
            "expansion_project",
            actor,
            site_id=site_id,
            name=name,
            status="proposed",
            additional_charge_points=additional_charge_points,
            additional_capacity_kw=additional_capacity_kw,
            budget_cents=budget_cents,
            target_on=target_on.isoformat(),
            business_case=business_case,
        )


def approve_project(
    conn: sqlite3.Connection, project_id: int, *, actor: str, approved_by: str, approved_on: date
) -> Record:
    """Approve a proposed project and seed its milestone gates."""
    approved_by = require_text(approved_by, "approval names its approver", code="blank_approver")
    with transaction(conn):
        project = load_in_status(
            conn,
            "expansion_project",
            project_id,
            ("proposed",),
            f"project {project_id} is {{status}}, not proposed",
            code="project_not_proposed",
        )
        budget_total = column_total(
            conn, "expansion_budget_line", "budgeted_cents", expansion_project_id=project_id
        )
        refuse_when(
            budget_total > as_int(project, "budget_cents"),
            f"budget lines total {budget_total} cents against a project budget"
            f" of {project['budget_cents']}; reconcile before approval",
            code="budget_lines_exceed",
        )
        return apply(
            conn,
            "expansion_project",
            project_id,
            actor,
            status="approved",
            approved_by=approved_by,
            approved_on=approved_on.isoformat(),
        )


def add_milestone(
    conn: sqlite3.Connection, project_id: int, *, actor: str, kind: str, due_on: date, owner: str
) -> Record:
    """Add one milestone gate to an approved or running project."""
    owner = require_text(owner, "a milestone needs its owner", code="blank_owner")
    require_choice(kind, MILESTONE_KINDS, "milestone kind", code="bad_milestone_kind")
    with transaction(conn):
        load_in_status(
            conn,
            "expansion_project",
            project_id,
            ("approved", "in_progress"),
            f"project {project_id} is {{status}}; milestones follow approval",
            code="project_not_approved",
        )
        refuse_if_exists(
            conn,
            "SELECT id FROM expansion_milestones WHERE expansion_project_id = ? AND kind = ?",
            (project_id, kind),
            f"project {project_id} already has a {kind} milestone {{id}}",
            code="milestone_exists",
        )
        return insert(
            conn,
            "expansion_milestone",
            actor,
            expansion_project_id=project_id,
            kind=kind,
            status="pending",
            due_on=due_on.isoformat(),
            owner=owner,
        )


def _milestones(conn: sqlite3.Connection, project_id: int) -> list[sqlite3.Row]:
    return child_rows(conn, "expansion_milestone", {"expansion_project_id": project_id})


def complete_milestone(
    conn: sqlite3.Connection, milestone_id: int, *, actor: str, done_on: date
) -> Record:
    """Complete a milestone once every earlier gate is done."""
    with transaction(conn):
        milestone = load_in_status(
            conn,
            "expansion_milestone",
            milestone_id,
            ("pending", "in_progress", "blocked"),
            f"milestone {milestone_id} is {{status}}; only open gates complete",
            code="milestone_not_open",
        )
        project_id = as_int(milestone, "expansion_project_id")
        earlier = [
            row
            for row in _milestones(conn, project_id)
            if _ORDER[str(row["kind"])] < _ORDER[as_str(milestone, "kind")]
            and row["status"] != "done"
        ]
        refuse_when(
            bool(earlier),
            f"{milestone['kind']} cannot complete before"
            f" {', '.join(str(row['kind']) for row in earlier)}",
            code="milestone_out_of_order",
        )
        completed = apply(
            conn,
            "expansion_milestone",
            milestone_id,
            actor,
            status="done",
            done_on=done_on.isoformat(),
            blocked_reason=None,
        )
        if as_str(load(conn, "expansion_project", project_id), "status") == "approved":
            apply(conn, "expansion_project", project_id, actor, status="in_progress")
        return completed


def block_milestone(
    conn: sqlite3.Connection, milestone_id: int, *, actor: str, reason: str
) -> Record:
    """Mark a milestone blocked with the reason named."""
    reason = require_text(reason, "a blocked milestone names its blocker", code="blank_blocker")
    return move_record(
        conn,
        "expansion_milestone",
        milestone_id,
        actor,
        ("pending", "in_progress"),
        "blocked",
        f"milestone {milestone_id} is {{status}}; only open gates block",
        code="milestone_not_open",
        blocked_reason=reason,
    )


def set_budget_line(
    conn: sqlite3.Connection,
    project_id: int,
    *,
    actor: str,
    category: str,
    budgeted_cents: int,
    notes: str | None = None,
) -> Record:
    """Set one category budget; lines may not exceed the project budget."""
    require_choice(category, BUDGET_CATEGORIES, "budget category", code="bad_budget_category")
    require_non_negative(budgeted_cents, "budgeted amount must not be negative", code="bad_budget")
    with transaction(conn):
        project = load_not_status(
            conn,
            "expansion_project",
            project_id,
            ("completed", "cancelled"),
            f"project {project_id} is {{status}}; its budget is closed",
            code="project_closed",
        )
        existing = find_row(
            conn, "expansion_budget_line", expansion_project_id=project_id, category=category
        )
        others = column_total(
            conn, "expansion_budget_line", "budgeted_cents", expansion_project_id=project_id
        )
        others -= int(existing["budgeted_cents"]) if existing is not None else 0
        refuse_when(
            others + budgeted_cents > as_int(project, "budget_cents"),
            f"budget lines would total {others + budgeted_cents} cents against"
            f" a project budget of {project['budget_cents']}",
            code="budget_lines_exceed",
        )
        if existing is not None:
            refuse_when(
                budgeted_cents < int(existing["committed_cents"]),
                f"{category} already committed {existing['committed_cents']} cents;"
                " budget cannot drop below commitment",
                code="budget_below_committed",
            )
            return apply(
                conn,
                "expansion_budget_line",
                int(existing["id"]),
                actor,
                budgeted_cents=budgeted_cents,
                notes=notes,
            )
        return insert(
            conn,
            "expansion_budget_line",
            actor,
            expansion_project_id=project_id,
            category=category,
            budgeted_cents=budgeted_cents,
            committed_cents=0,
            spent_cents=0,
            notes=notes,
        )


def _budget_line(conn: sqlite3.Connection, project_id: int, category: str) -> Record:
    row = require_row(
        find_row(conn, "expansion_budget_line", expansion_project_id=project_id, category=category),
        f"project {project_id} has no {category} budget line",
        code="budget_line_missing",
    )
    return load(conn, "expansion_budget_line", int(row["id"]))


def _adjust_line(
    conn: sqlite3.Connection,
    project_id: int,
    actor: str,
    category: str,
    field: str,
    limit_field: str,
    amount_cents: int,
    message: str,
    code: str,
) -> Record:
    """Add to one budget-line money field, never past its limit field."""
    with transaction(conn):
        line = _budget_line(conn, project_id, category)
        adjusted = as_int(line, field) + amount_cents
        refuse_when(
            adjusted > as_int(line, limit_field),
            message.format(category=category, adjusted=adjusted, limit=line[limit_field]),
            code=code,
        )
        return apply(conn, "expansion_budget_line", as_int(line, "id"), actor, **{field: adjusted})


def commit_spend(
    conn: sqlite3.Connection, project_id: int, *, actor: str, category: str, amount_cents: int
) -> Record:
    """Commit spend against a category, within its budget."""
    require_positive_cents(amount_cents, "committed amount")
    return _adjust_line(
        conn,
        project_id,
        actor,
        category,
        "committed_cents",
        "budgeted_cents",
        amount_cents,
        "{category} commitment would reach {adjusted} cents against a budget of {limit};"
        " raise the budget line first so the overrun is approved, not absorbed",
        "commitment_exceeds_budget",
    )


def record_spend(
    conn: sqlite3.Connection, project_id: int, *, actor: str, category: str, amount_cents: int
) -> Record:
    """Record actual spend, never beyond what was committed."""
    require_positive_cents(amount_cents, "spent amount")
    return _adjust_line(
        conn,
        project_id,
        actor,
        category,
        "spent_cents",
        "committed_cents",
        amount_cents,
        "{category} spend would reach {adjusted} cents against {limit} committed;"
        " commit before spending",
        "spend_exceeds_commitment",
    )


def complete_project(
    conn: sqlite3.Connection, project_id: int, *, actor: str, completed_on: date
) -> Record:
    """Complete the project and raise the site's grid capacity."""
    with transaction(conn):
        project = load_in_status(
            conn,
            "expansion_project",
            project_id,
            ("approved", "in_progress"),
            f"project {project_id} is {{status}}; only a live project completes",
            code="project_not_live",
        )
        kinds_done = {
            str(row["kind"]) for row in _milestones(conn, project_id) if row["status"] == "done"
        }
        missing = [kind for kind in MILESTONE_KINDS if kind not in kinds_done]
        refuse_when(
            bool(missing),
            f"project {project_id} cannot complete; milestones outstanding: {', '.join(missing)}",
            code="milestones_outstanding",
        )
        site = load(conn, "site", as_int(project, "site_id"))
        new_capacity = as_int(site, "grid_capacity_kw") + as_int(project, "additional_capacity_kw")
        apply(conn, "site", as_int(site, "id"), actor, grid_capacity_kw=new_capacity)
        completed = apply(
            conn,
            "expansion_project",
            project_id,
            actor,
            status="completed",
            completed_on=completed_on.isoformat(),
        )
        return {
            "project": completed,
            "site_id": as_int(site, "id"),
            "grid_capacity_kw": new_capacity,
            "capacity_added_kw": as_int(project, "additional_capacity_kw"),
        }


def cancel_project(conn: sqlite3.Connection, project_id: int, *, actor: str, reason: str) -> Record:
    """Cancel a project, refusing once money is spent."""
    reason = require_text(reason, "cancelling a project states why", code="blank_cancel_reason")
    with transaction(conn):
        load_not_status(
            conn,
            "expansion_project",
            project_id,
            ("completed", "cancelled"),
            f"project {project_id} is {{status}}",
            code="project_closed",
        )
        spent = column_total(
            conn, "expansion_budget_line", "spent_cents", expansion_project_id=project_id
        )
        refuse_when(
            bool(spent),
            f"project {project_id} has spent {spent} cents; spent projects close out, not cancel",
            code="project_has_spend",
        )
        return apply(
            conn,
            "expansion_project",
            project_id,
            actor,
            status="cancelled",
            cancelled_reason=reason,
        )


def project_summary(conn: sqlite3.Connection, project_id: int, today: date) -> Record:
    """One project: milestone gates, budget burn and target slip."""
    project = load(conn, "expansion_project", project_id)
    milestones = sorted(_milestones(conn, project_id), key=lambda row: _ORDER[str(row["kind"])])
    lines = [
        dict(row)
        for row in child_rows(
            conn, "expansion_budget_line", {"expansion_project_id": project_id}, order_by="category"
        )
    ]
    budget = totals_of(lines, ("budgeted_cents", "committed_cents", "spent_cents"))
    done = sum(1 for row in milestones if row["status"] == "done")
    budget["unallocated_cents"] = as_int(project, "budget_cents") - as_int(budget, "budgeted_cents")
    budget["spent_permille_of_budget"] = (
        permille_of(as_int(budget, "spent_cents"), as_int(project, "budget_cents"))
        if as_int(project, "budget_cents")
        else None
    )
    return {
        "project": project,
        "milestones": [
            {
                "milestone_id": int(row["id"]),
                "kind": str(row["kind"]),
                "status": str(row["status"]),
                "due_on": str(row["due_on"]),
                "owner": str(row["owner"]),
                "days_overdue": max(0, (today - date.fromisoformat(str(row["due_on"]))).days)
                if row["status"] != "done"
                else 0,
            }
            for row in milestones
        ],
        "milestones_done_permille": permille_of(done, len(milestones)) if milestones else None,
        "budget": budget,
        "target_slip_days": (today - date.fromisoformat(as_str(project, "target_on"))).days
        if as_str(project, "status") not in ("completed", "cancelled")
        else None,
    }


def expansion_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Pipeline and capital committed for projects targeting a period."""
    period = checked_period(start, end)
    projects = grouped_rows(
        conn,
        "expansion_project",
        "status",
        date_field="target_on",
        period=period,
        sums=("budget_cents", "additional_capacity_kw", "additional_charge_points"),
    )
    live = [row for row in projects if row["status"] != "cancelled"]
    capacity = rows_sum(live, "additional_capacity_kw")
    budget = rows_sum(live, "budget_cents")
    blocked = conn.execute(
        "SELECT COUNT(*) AS n FROM expansion_milestones em"
        " JOIN expansion_projects ep ON ep.id = em.expansion_project_id"
        " WHERE em.status = 'blocked' AND ep.target_on >= ? AND ep.target_on <= ?",
        (period[0], period[1]),
    ).fetchone()
    return {
        "period": period,
        "projects": rows_total(projects),
        "by_status": grouped_counts(projects),
        "capacity_planned_kw": capacity,
        "charge_points_planned": rows_sum(live, "additional_charge_points"),
        "budget_cents": budget,
        "cost_per_kw_cents": budget // capacity if capacity else None,
        "blocked_milestones": int(blocked["n"]),
    }


def expansion_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Expansion trend against the previous equal period.

    The expansion metrics for ``start``..``end`` beside the equal
    window before it, one delta per expansion metric.
    """
    return period_trend(conn, start, end, expansion_report)

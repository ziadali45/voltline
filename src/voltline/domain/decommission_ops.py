"""Decommission operations: removals, restoration, sign-off.

Sign-off is refused while removals are pending or restoration
is unrecorded, so a site cannot be handed back half-cleared.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    insert,
    load,
    require_choice,
    require_text,
    rows_total,
)
from voltline.domain.family import load_in_status, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.specs_decommission import DISPOSAL_ROUTES
from voltline.store import Record, transaction


def plan_decommission(conn: sqlite3.Connection, *, actor: str,
                      site_id: int, reason: str, starts_on: date,
                      budget_cents: int = 0) -> Record:
    """Plan decommissioning of a site."""
    refuse_when(budget_cents < 0, "budget must not be negative", code="bad_budget",
                error=ValidationError)
    stated_reason = require_text(reason, "a project states its reason",
                                 code="blank_reason")
    with transaction(conn):
        project_site = load(conn, "site", site_id)
        live = conn.execute(
            "SELECT id FROM decommission_projects WHERE site_id = ?"
            " AND status IN ('planned', 'in_progress', 'restored')",
            (site_id,)).fetchone()
        if live is not None:
            raise StateError("site already has a live project",
                             code="decommission_in_progress")
        return insert(conn, "decommission_project", actor,
                      site_id=as_int(project_site, "id"),
                      status="planned", reason=stated_reason,
                      starts_on=starts_on.isoformat(), budget_cents=budget_cents)


def add_removal(conn: sqlite3.Connection, project_id: int, *,
                actor: str, asset_label: str,
                disposal: str) -> Record:
    """Schedule removal of one asset."""
    require_choice(disposal, DISPOSAL_ROUTES, "disposal", code="bad_disposal")
    label = require_text(asset_label, "a removal labels its asset",
                         code="blank_asset_label")
    with transaction(conn):
        project = load_in_status(conn, "decommission_project", project_id,
                                 ("planned", "in_progress"),
                                 f"cannot add removals to decommission_project {project_id} while"
                                 " it is" " {status} (allowed: planned, in_progress)",
                                 code="invalid_state")
        if project["status"] == "planned":
            apply(conn, "decommission_project", project_id, actor, status="in_progress")
        return insert(conn, "asset_removal", actor,
                      decommission_project_id=project_id,
                      status="pending", asset_label=label,
                      disposal=disposal)


def complete_removal(conn: sqlite3.Connection, removal_id: int, *,
                     actor: str, removed_on: date,
                     proceeds_cents: int = 0) -> Record:
    """Record an asset removed and any proceeds."""
    refuse_when(proceeds_cents < 0, "proceeds must not be negative", code="bad_proceeds",
                error=ValidationError)
    with transaction(conn):
        load_in_status(conn, "asset_removal", removal_id, ("pending",),
                       f"cannot complete asset_removal {removal_id} while it is" " {status}"
                       " (allowed: pending)", code="invalid_state")
        return apply(conn, "asset_removal", removal_id, actor,
                     status="disposed",
                     removed_on=removed_on.isoformat(),
                     proceeds_cents=proceeds_cents)


def record_restoration(conn: sqlite3.Connection, project_id: int, *,
                       actor: str, works: str, cost_cents: int,
                       completed_on: date,
                       inspector: str) -> Record:
    """Record ground restoration and its cost against budget."""
    refuse_when(cost_cents < 0, "cost must not be negative", code="bad_restoration_cost",
                error=ValidationError)
    stated_works = require_text(works, "restoration states its works",
                                code="blank_works")
    named_inspector = require_text(
        inspector, "restoration names its inspector",
        code="blank_inspector")
    with transaction(conn):
        project = load_in_status(conn, "decommission_project", project_id,
                                 ("in_progress", "restored"),
                                 f"cannot restore decommission_project {project_id} while it"
                                 " is" " {status} (allowed: in_progress, restored)",
                                 code="invalid_state")
        restoration = insert(
            conn, "site_restoration", actor,
            decommission_project_id=project_id, works=stated_works,
            cost_cents=cost_cents, completed_on=completed_on.isoformat(),
            inspector=named_inspector)
        apply(conn, "decommission_project", project_id, actor, status="restored",
              spent_cents=as_int(project, "spent_cents") + cost_cents)
        return restoration


def sign_off(conn: sqlite3.Connection, project_id: int, *,
             actor: str, signed_off_on: date) -> Record:
    """Sign off once removals are done and restoration recorded."""
    with transaction(conn):
        load_in_status(conn, "decommission_project", project_id, ("restored",),
                       f"cannot sign off decommission_project {project_id} while it is" " {status}"
                       " (allowed: restored)", code="invalid_state")
        pending = conn.execute(
            "SELECT COUNT(*) AS n FROM asset_removals"
            " WHERE decommission_project_id = ?"
            " AND status = 'pending'", (project_id,)).fetchone()["n"]
        if pending:
            raise StateError(f"{pending} removals still pending",
                             code="removals_pending")
        return apply(conn, "decommission_project", project_id, actor,
                     status="signed_off",
                     signed_off_on=signed_off_on.isoformat())


def decommission_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Projects started, disposal routes and proceeds."""
    project_period = checked_period(start, end)
    projects = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(spent_cents) AS spent"
        " FROM decommission_projects WHERE starts_on >= ?"
        " AND starts_on <= ? GROUP BY status", (project_period[0], project_period[1])).fetchall()
    removals = conn.execute(
        "SELECT disposal, COUNT(*) AS n,"
        " SUM(proceeds_cents) AS proceeds FROM asset_removals"
        " WHERE removed_on >= ? AND removed_on <= ? GROUP BY disposal",
        (project_period[0], project_period[1])).fetchall()
    return {"period": project_period,
            "project_count": rows_total(projects),
            "projects_by_status": grouped_counts(projects),
            "spent_cents": sum(int(row["spent"]) for row in projects),
            "removals_by_disposal": {row["disposal"]: int(row["n"])
                                     for row in removals},
            "proceeds_cents": sum(int(row["proceeds"])
                                  for row in removals)}

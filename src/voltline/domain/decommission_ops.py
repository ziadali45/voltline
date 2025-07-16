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
    count_by,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

DISPOSAL_ROUTES = ("reuse", "recycle", "scrap", "return_to_owner")


def plan_decommission(conn: sqlite3.Connection, *, actor: str,
                      site_id: int, reason: str, starts_on: date,
                      budget_cents: int = 0) -> Record:
    """Plan decommissioning of a site."""
    if budget_cents < 0:
        raise ValidationError("budget must not be negative",
                              code="bad_budget")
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
                      starts_on=starts_on.isoformat(),
                      budget_cents=budget_cents)


def add_removal(conn: sqlite3.Connection, project_id: int, *,
                actor: str, asset_label: str,
                disposal: str) -> Record:
    """Schedule removal of one asset."""
    if disposal not in DISPOSAL_ROUTES:
        raise ValidationError(f"unknown disposal {disposal!r}",
                              code="bad_disposal")
    label = require_text(asset_label, "a removal labels its asset",
                         code="blank_asset_label")
    with transaction(conn):
        project = load(conn, "decommission_project", project_id)
        require_status(project, "decommission_project",
                       ("planned", "in_progress"), "add removals to")
        if project["status"] == "planned":
            apply(conn, "decommission_project", project_id, actor,
                  status="in_progress")
        return insert(conn, "asset_removal", actor,
                      decommission_project_id=project_id,
                      status="pending", asset_label=label,
                      disposal=disposal)


def complete_removal(conn: sqlite3.Connection, removal_id: int, *,
                     actor: str, removed_on: date,
                     proceeds_cents: int = 0) -> Record:
    """Record an asset removed and any proceeds."""
    if proceeds_cents < 0:
        raise ValidationError("proceeds must not be negative",
                              code="bad_proceeds")
    with transaction(conn):
        removal = load(conn, "asset_removal", removal_id)
        require_status(removal, "asset_removal", ("pending",),
                       "complete")
        return apply(conn, "asset_removal", removal_id, actor,
                     status="disposed",
                     removed_on=removed_on.isoformat(),
                     proceeds_cents=proceeds_cents)


def record_restoration(conn: sqlite3.Connection, project_id: int, *,
                       actor: str, works: str, cost_cents: int,
                       completed_on: date,
                       inspector: str) -> Record:
    """Record ground restoration and its cost against budget."""
    if cost_cents < 0:
        raise ValidationError("cost must not be negative",
                              code="bad_restoration_cost")
    stated_works = require_text(works, "restoration states its works",
                                code="blank_works")
    named_inspector = require_text(
        inspector, "restoration names its inspector",
        code="blank_inspector")
    with transaction(conn):
        project = load(conn, "decommission_project", project_id)
        require_status(project, "decommission_project",
                       ("in_progress", "restored"), "restore")
        restoration = insert(
            conn, "site_restoration", actor,
            decommission_project_id=project_id, works=stated_works,
            cost_cents=cost_cents,
            completed_on=completed_on.isoformat(),
            inspector=named_inspector)
        apply(conn, "decommission_project", project_id, actor,
              status="restored",
              spent_cents=as_int(project, "spent_cents") + cost_cents)
        return restoration


def sign_off(conn: sqlite3.Connection, project_id: int, *,
             actor: str, signed_off_on: date) -> Record:
    """Sign off once removals are done and restoration recorded."""
    with transaction(conn):
        project = load(conn, "decommission_project", project_id)
        require_status(project, "decommission_project", ("restored",),
                       "sign off")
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
        "SELECT status, budget_cents, spent_cents"
        " FROM decommission_projects WHERE starts_on >= ?"
        " AND starts_on <= ?",
        (project_period[0], project_period[1])).fetchall()
    removals = conn.execute(
        "SELECT disposal, proceeds_cents FROM asset_removals"
        " WHERE removed_on >= ? AND removed_on <= ?",
        (project_period[0], project_period[1])).fetchall()
    return {"period": project_period, "project_count": len(projects),
            "projects_by_status": count_by(
                row["status"] for row in projects),
            "spent_cents": sum(int(row["spent_cents"])
                               for row in projects),
            "removals_by_disposal": count_by(
                row["disposal"] for row in removals),
            "proceeds_cents": sum(int(row["proceeds_cents"])
                                  for row in removals)}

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

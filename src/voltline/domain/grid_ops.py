"""Grid operations: constraints, flexibility and curtailment.

A constraint caps a site for a window; offers sell flexibility
against it and curtailment events measure delivery. Settlement pays
for delivered kilowatts only, and a shortfall completes as failed
rather than being rounded up to the target.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    require_status,
    transition,
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts


def _window(starts_at: datetime, ends_at: datetime, label: str) -> None:
    if ends_at <= starts_at:
        raise ValidationError(
            f"{label} ends {format_ts(ends_at)} at or before it starts"
            f" {format_ts(starts_at)}", code=f"{label}_window")


def announce_constraint(
    conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str,
    limit_kw: int, starts_at: datetime, ends_at: datetime, source: str,
    reference: str | None = None,
) -> Record:
    """Announce a grid constraint; one live cap per site and kind."""
    _window(starts_at, ends_at, "constraint")
    if limit_kw <= 0:
        raise ValidationError("limit must be positive", code="bad_limit_kw")
    with transaction(conn):
        site = load(conn, "site", site_id)
        require_status(site, "site", ("planned", "active", "maintenance"),
                       "constrain")
        clash = conn.execute(
            "SELECT id FROM grid_constraints WHERE site_id = ? AND kind = ?"
            " AND status IN ('announced', 'active')"
            " AND starts_at < ? AND ends_at > ?",
            (site_id, kind, format_ts(ends_at),
             format_ts(starts_at))).fetchone()
        if clash is not None:
            raise ConflictError(
                f"constraint {int(clash['id'])} already caps this site"
                f" for {kind} in that window", code="constraint_overlap")
        return insert(conn, "grid_constraint", actor, site_id=site_id,
            kind=kind, limit_kw=limit_kw, starts_at=format_ts(starts_at),
            ends_at=format_ts(ends_at), status="announced", source=source,
            reference=reference)


def activate_constraint(conn: sqlite3.Connection, constraint_id: int,
                        *, actor: str, moment: datetime) -> Record:
    """Activate an announced constraint inside its window."""
    with transaction(conn):
        constraint = load(conn, "grid_constraint", constraint_id)
        require_status(constraint, "grid_constraint", ("announced",),
                       "activate")
        stamp = format_ts(moment)
        if not as_str(constraint, "starts_at") <= stamp \
                < as_str(constraint, "ends_at"):
            raise ConflictError(
                f"constraint {constraint_id} window"
                f" {constraint['starts_at']}..{constraint['ends_at']}"
                f" does not include {stamp}", code="constraint_not_current")
        return apply(conn, "grid_constraint", constraint_id, actor,
                     status="active")


def lift_constraint(conn: sqlite3.Connection, constraint_id: int,
                    *, actor: str) -> Record:
    return transition(conn, "grid_constraint", constraint_id, actor=actor,
                      allowed=("announced", "active"), target="lifted",
                      verb="lift")


def sweep_expired_constraints(conn: sqlite3.Connection, *, actor: str,
                              moment: datetime) -> Record:
    """Expire announced or active constraints whose window has ended."""
    expired = 0
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM grid_constraints"
            " WHERE status IN ('announced', 'active') AND ends_at <= ?"
            " ORDER BY ends_at, id", (format_ts(moment),)).fetchall()
        for row in rows:
            apply(conn, "grid_constraint", int(row["id"]), actor,
                  status="expired")
            expired += 1
    return {"expired": expired, "moment": format_ts(moment),
            "limit_kw_total": sum(
                as_int(load(conn, "grid_constraint", int(r["id"])),
                       "limit_kw") for r in rows)}

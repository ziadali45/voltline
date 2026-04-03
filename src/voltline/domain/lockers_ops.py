"""Locker operations: staff lockers and audits."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_lockers import AUDIT_RESULTS
from voltline.store import Record, transaction


def register_locker(conn: sqlite3.Connection, *, actor: str,
                    site_id: int, label: str,
                    team: str | None) -> Record:
    """Register a staff locker."""
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "staff_locker", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "a locker carries a label",
                          code="blank_locker_label"),
                      team=team, status="free")


def allocate_locker(conn: sqlite3.Connection, locker_id: int, *,
                    actor: str, holder: str,
                    allocated_on: date) -> Record:
    """Allocate a free staff locker."""
    with transaction(conn):
        locker = load(conn, "staff_locker", locker_id)
        require_status(locker, "staff_locker", ("free",),
                       "allocate")
        return apply(conn, "staff_locker", locker_id, actor,
                     status="allocated",
                     holder=require_text(
                         holder, "a locker names its holder",
                         code="blank_locker_holder"),
                     allocated_on=allocated_on.isoformat())


def audit_locker(conn: sqlite3.Connection, locker_id: int, *,
                 actor: str, result: str, auditor: str,
                 audited_on: date) -> Record:
    """Audit a locker; cleared lockers return to free."""
    if result not in AUDIT_RESULTS:
        raise ValidationError(f"unknown audit result {result!r}",
                              code="bad_audit_result")
    with transaction(conn):
        load(conn, "staff_locker", locker_id)
        audit = insert(conn, "locker_audit", actor,
                       staff_locker_id=locker_id, result=result,
                       auditor=require_text(
                           auditor, "an audit names its auditor",
                           code="blank_auditor"),
                       audited_on=audited_on.isoformat())
        if result == "cleared":
            apply(conn, "staff_locker", locker_id, actor,
                  status="free", holder=None)
        elif result == "damaged":
            apply(conn, "staff_locker", locker_id, actor,
                  status="damaged")
        return audit


def lockers_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Lockers allocated and audits in a period."""
    lockers_period = checked_period(start, end)
    lockers = conn.execute(
        "SELECT status, COUNT(*) AS n FROM staff_lockers"
        " GROUP BY status").fetchall()
    audits = conn.execute(
        "SELECT result, COUNT(*) AS n FROM locker_audits"
        " WHERE audited_on >= ? AND audited_on <= ?"
        " GROUP BY result",
        (lockers_period[0], lockers_period[1])).fetchall()
    total = sum(int(row["n"]) for row in lockers)
    return {"period": lockers_period, "locker_count": total,
            "allocated_permille": permille_of(
                sum(int(row["n"]) for row in lockers
                    if row["status"] == "allocated"), total),
            "audit_count": sum(int(row["n"]) for row in audits)}

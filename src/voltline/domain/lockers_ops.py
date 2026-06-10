"""Locker operations: staff lockers and audits."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, move_record
from voltline.specs_lockers import AUDIT_RESULTS
from voltline.store import Record

_AUDIT_UPDATES: dict[str, dict[str, object]] = {
    "cleared": {"status": "free", "holder": None},
    "damaged": {"status": "damaged"},
}


def register_locker(conn: sqlite3.Connection, *, actor: str, site_id: int, label: str,
                    team: str | None) -> Record:
    """Register a staff locker."""
    return create_child(conn, actor, "staff_locker", "site", site_id, "site_id",
                        label=require_text(label, "a locker carries a label",
                                           code="blank_locker_label"),
                        team=team, status="free")


def allocate_locker(conn: sqlite3.Connection, locker_id: int, *, actor: str, holder: str,
                    allocated_on: date) -> Record:
    """Allocate a free staff locker."""
    return move_record(conn, "staff_locker", locker_id, actor, ("free",), "allocated",
                       f"cannot allocate staff_locker {locker_id} while it is"
                       " {status} (allowed: free)", code="invalid_state",
                       holder=require_text(holder, "a locker names its holder",
                                           code="blank_locker_holder"),
                       allocated_on=allocated_on.isoformat())


def audit_locker(conn: sqlite3.Connection, locker_id: int, *, actor: str, result: str,
                 auditor: str, audited_on: date) -> Record:
    """Audit a locker; cleared lockers return to free."""
    require_choice(result, AUDIT_RESULTS, "audit result", code="bad_audit_result")
    updates = _AUDIT_UPDATES.get(result)
    return create_child(conn, actor, "locker_audit", "staff_locker", locker_id,
                        "staff_locker_id", updates, result=result,
                        auditor=require_text(auditor, "an audit names its auditor",
                                             code="blank_auditor"),
                        audited_on=audited_on.isoformat())


def lockers_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Lockers allocated and audits in a period."""
    return family_report(conn, start, end, "staff_locker", "locker_audit",
                         child_group="result", child_date="audited_on", count_key="locker_count",
                         good_status="allocated", permille_key="allocated_permille",
                         child_count_key="audit_count")

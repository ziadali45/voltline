"""Onboarding operations: checks gate partner go-live.

A partner goes live only when every check has passed or been
waived; failed checks keep the partner in checks.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    checked_period,
    grouped_counts,
    insert,
    require_choice,
    require_text,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    load_in_status,
    move_record,
    refuse_when,
    require_unique,
    tally_grouped,
)
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.specs_onboarding import CHECK_KINDS
from voltline.store import Record, transaction


def start_onboarding(conn: sqlite3.Connection, *, actor: str, partner_name: str,
                     contact_email: str, started_on: date) -> Record:
    """Start onboarding a partner."""
    named_partner = require_text(partner_name, "onboarding names its partner",
                                 code="blank_partner_name")
    email = require_text(contact_email, "onboarding names a contact email",
                         code="blank_contact_email").lower()
    refuse_when("@" not in email, "email must contain @", code="bad_contact_email",
                error=ValidationError)
    with transaction(conn):
        clash = conn.execute("SELECT id FROM partner_onboardings WHERE contact_email = ?"
                             " AND status != 'abandoned'", (email,)).fetchone()
        refuse_when(clash is not None, "partner already onboarding", code="onboarding_exists")
        return insert(conn, "partner_onboarding", actor, status="started",
                      partner_name=named_partner, contact_email=email,
                      started_on=started_on.isoformat())


def add_check(conn: sqlite3.Connection, onboarding_id: int, *, actor: str, kind: str,
              owner: str, due_on: date) -> Record:
    """Add a go-live check to an onboarding."""
    require_choice(kind, CHECK_KINDS, "check kind", code="bad_check_kind")
    check_owner = require_text(owner, "a check names its owner", code="blank_check_owner")
    with transaction(conn):
        onboarding = load_in_status(conn, "partner_onboarding", onboarding_id,
                                    ("started", "in_checks"),
                                    f"cannot add checks to partner_onboarding {onboarding_id}"
                                    " while it is {status} (allowed: started, in_checks)",
                                    code="invalid_state")
        require_unique(conn, "onboarding_check", f"{kind} check already pending",
                       code="check_already_pending", partner_onboarding_id=onboarding_id,
                       kind=kind, status="pending")
        updates: dict[str, object] | None = (
            {"status": "in_checks"} if onboarding["status"] == "started" else None)
        return create_child(conn, actor, "onboarding_check", "partner_onboarding",
                            onboarding_id, "partner_onboarding_id", updates, status="pending",
                            kind=kind, owner=check_owner, due_on=due_on.isoformat())


def decide_check(conn: sqlite3.Connection, check_id: int, *, actor: str, outcome: str,
                 decided_on: date) -> Record:
    """Pass, fail or waive a check."""
    require_choice(outcome, ("passed", "failed", "waived"), "outcome", code="bad_check_outcome")
    return move_record(conn, "onboarding_check", check_id, actor, ("pending",), outcome,
                       f"cannot decide onboarding_check {check_id} while it is"
                       " {status} (allowed: pending)", code="invalid_state",
                       decided_on=decided_on.isoformat())


def go_live(conn: sqlite3.Connection, onboarding_id: int, *, actor: str,
            live_on: date) -> Record:
    """Take a partner live once all checks pass or are waived."""
    with transaction(conn):
        load_in_status(conn, "partner_onboarding", onboarding_id, ("in_checks", "ready"),
                       f"cannot go live partner_onboarding {onboarding_id} while it is"
                       " {status} (allowed: in_checks, ready)", code="invalid_state")
        blockers = conn.execute(
            "SELECT COUNT(*) AS n FROM onboarding_checks WHERE partner_onboarding_id = ?"
            " AND status IN ('pending', 'failed')", (onboarding_id,)).fetchone()["n"]
        refuse_when(bool(blockers), f"{blockers} checks still block go-live",
                    code="checks_block_go_live")
        return apply(conn, "partner_onboarding", onboarding_id, actor, status="live",
                     live_on=live_on.isoformat())


def onboarding_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Onboardings started and check outcomes in a period."""
    onboarding_period = checked_period(start, end)
    partners = grouped_rows(conn, "partner_onboarding", "status", date_field="started_on",
                            period=onboarding_period)
    checks = conn.execute(
        "SELECT status, kind, COUNT(*) AS n FROM onboarding_checks"
        " WHERE due_on >= ? AND due_on <= ? GROUP BY status, kind",
        (onboarding_period[0], onboarding_period[1])).fetchall()
    return {"period": onboarding_period, "partner_count": rows_total(partners),
            "partners_by_status": grouped_counts(partners),
            "checks_by_status": tally_grouped(checks, "status"),
            "checks_by_kind": tally_grouped(checks, "kind")}

"""Onboarding operations: checks gate partner go-live.

A partner goes live only when every check has passed or been
waived; failed checks keep the partner in checks.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

CHECK_KINDS = ("identity", "banking", "contract", "site_survey",
               "training", "insurance")


def start_onboarding(conn: sqlite3.Connection, *, actor: str,
                     partner_name: str, contact_email: str,
                     started_on: date) -> Record:
    """Start onboarding a partner."""
    named_partner = require_text(partner_name,
                                 "onboarding names its partner",
                                 code="blank_partner_name")
    email = require_text(contact_email,
                         "onboarding names a contact email",
                         code="blank_contact_email").lower()
    if "@" not in email:
        raise ValidationError("email must contain @",
                              code="bad_contact_email")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM partner_onboardings"
            " WHERE contact_email = ? AND status != 'abandoned'",
            (email,)).fetchone()
        if clash is not None:
            raise StateError("partner already onboarding",
                             code="onboarding_exists")
        return insert(conn, "partner_onboarding", actor,
                      status="started", partner_name=named_partner,
                      contact_email=email,
                      started_on=started_on.isoformat())


def add_check(conn: sqlite3.Connection, onboarding_id: int, *,
              actor: str, kind: str, owner: str,
              due_on: date) -> Record:
    """Add a go-live check to an onboarding."""
    if kind not in CHECK_KINDS:
        raise ValidationError(f"unknown check kind {kind!r}",
                              code="bad_check_kind")
    check_owner = require_text(owner, "a check names its owner",
                               code="blank_check_owner")
    with transaction(conn):
        onboarding = load(conn, "partner_onboarding", onboarding_id)
        require_status(onboarding, "partner_onboarding",
                       ("started", "in_checks"), "add checks to")
        clash = conn.execute(
            "SELECT id FROM onboarding_checks"
            " WHERE partner_onboarding_id = ? AND kind = ?"
            " AND status = 'pending'",
            (onboarding_id, kind)).fetchone()
        if clash is not None:
            raise StateError(f"{kind} check already pending",
                             code="check_already_pending")
        if onboarding["status"] == "started":
            apply(conn, "partner_onboarding", onboarding_id, actor,
                  status="in_checks")
        return insert(conn, "onboarding_check", actor,
                      partner_onboarding_id=onboarding_id,
                      status="pending", kind=kind, owner=check_owner,
                      due_on=due_on.isoformat())


def decide_check(conn: sqlite3.Connection, check_id: int, *,
                 actor: str, outcome: str,
                 decided_on: date) -> Record:
    """Pass, fail or waive a check."""
    if outcome not in ("passed", "failed", "waived"):
        raise ValidationError(f"unknown outcome {outcome!r}",
                              code="bad_check_outcome")
    with transaction(conn):
        check = load(conn, "onboarding_check", check_id)
        require_status(check, "onboarding_check", ("pending",),
                       "decide")
        return apply(conn, "onboarding_check", check_id, actor,
                     status=outcome,
                     decided_on=decided_on.isoformat())

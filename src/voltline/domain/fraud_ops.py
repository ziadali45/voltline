"""Fraud operations: cases, scored signals, account holds.

A case's risk score is the sum of its live signals, capped at
1000, recomputed in the same transaction whenever a signal is
added or dismissed. Holds expire on their date via a sweep;
releasing early needs grounds. Closing a case releases nothing
automatically — holds are separate decisions.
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

OUTCOMES = ("confirmed", "cleared", "inconclusive")


def open_case(conn: sqlite3.Connection, *, actor: str, customer_id: int,
              summary: str, opened_on: date,
              exposure_cents: int = 0,
              assigned_to: str | None = None) -> Record:
    """Open a fraud case for a customer with no live case."""
    summary = require_text(summary, "a fraud case states its summary",
                           code="blank_case_summary")
    if exposure_cents < 0:
        raise ValidationError("exposure must not be negative",
                              code="bad_exposure")
    with transaction(conn):
        load(conn, "customer", customer_id)
        live = conn.execute(
            "SELECT id FROM fraud_cases WHERE customer_id = ?"
            " AND status IN ('open', 'investigating')",
            (customer_id,)).fetchone()
        if live is not None:
            raise StateError(f"customer {customer_id} already has live "
                             f"fraud case {live['id']}",
                             code="case_already_open")
        return insert(conn, "fraud_case", actor, customer_id=customer_id,
                      status="open", summary=summary, risk_score=0,
                      exposure_cents=exposure_cents,
                      opened_on=opened_on.isoformat(),
                      assigned_to=assigned_to)


def assign_case(conn: sqlite3.Connection, case_id: int, *, actor: str,
                assigned_to: str) -> Record:
    """Assign a live case to an investigator."""
    assignee = require_text(assigned_to, "assignment names an investigator",
                            code="blank_assignee")
    with transaction(conn):
        case = load(conn, "fraud_case", case_id)
        require_status(case, "fraud_case", ("open", "investigating"),
                       "assign")
        return apply(conn, "fraud_case", case_id, actor,
                     status="investigating", assigned_to=assignee)


def _rescore(conn: sqlite3.Connection, case_id: int, actor: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(score), 0) AS total FROM fraud_signals"
        " WHERE fraud_case_id = ? AND dismissed_reason IS NULL",
        (case_id,)).fetchone()
    score = min(1000, int(row["total"]))
    apply(conn, "fraud_case", case_id, actor, risk_score=score)
    return score


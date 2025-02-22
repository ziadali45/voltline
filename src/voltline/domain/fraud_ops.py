"""Fraud operations: cases, scored signals, account holds.

A case's risk score is the sum of its live signals, capped at
1000, recomputed in the same transaction whenever a signal is
added or dismissed. Holds expire on their date via a sweep;
releasing early needs grounds. Closing a case releases nothing
automatically — holds are separate decisions.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_fraud import HOLD_KINDS, SIGNAL_KINDS, SIGNAL_SOURCES
from voltline.store import Record, transaction
from voltline.timeutil import format_ts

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


def add_signal(conn: sqlite3.Connection, case_id: int, *, actor: str,
               kind: str, source: str, score: int,
               observed_at: datetime, detail: str) -> Record:
    """Add scored evidence to a live case and rescore it."""
    if kind not in SIGNAL_KINDS:
        raise ValidationError(f"unknown signal kind {kind!r}",
                              code="bad_signal_kind")
    if source not in SIGNAL_SOURCES:
        raise ValidationError(f"unknown signal source {source!r}",
                              code="bad_signal_source")
    if not 1 <= score <= 1000:
        raise ValidationError("signal score sits outside 1..1000",
                              code="bad_signal_score")
    detail = require_text(detail, "a signal states what was observed",
                          code="blank_signal_detail")
    with transaction(conn):
        case = load(conn, "fraud_case", case_id)
        require_status(case, "fraud_case", ("open", "investigating"),
                       "add signals to")
        signal = insert(conn, "fraud_signal", actor,
                        fraud_case_id=case_id, kind=kind, source=source,
                        score=score, observed_at=format_ts(observed_at),
                        detail=detail)
        total = _rescore(conn, case_id, actor)
        return {**signal, "case_risk_score": total}


def dismiss_signal(conn: sqlite3.Connection, signal_id: int, *,
                   actor: str, reason: str) -> Record:
    """Dismiss a signal as explained, and rescore its case."""
    grounds = require_text(reason, "dismissing a signal states why",
                           code="blank_dismissal")
    with transaction(conn):
        signal = load(conn, "fraud_signal", signal_id)
        if signal.get("dismissed_reason") is not None:
            raise StateError(f"signal {signal_id} is already dismissed",
                             code="signal_dismissed")
        dismissed = apply(conn, "fraud_signal", signal_id, actor,
                          dismissed_reason=grounds)
        total = _rescore(conn, as_int(signal, "fraud_case_id"), actor)
        return {**dismissed, "case_risk_score": total}


def close_case(conn: sqlite3.Connection, case_id: int, *, actor: str,
               outcome: str, closed_on: date,
               outcome_note: str) -> Record:
    """Close a case with an outcome and the reasoning kept."""
    if outcome not in OUTCOMES:
        raise ValidationError(f"unknown case outcome {outcome!r}",
                              code="bad_outcome")
    note = require_text(outcome_note, "closing a case states the outcome",
                        code="blank_outcome_note")
    with transaction(conn):
        case = load(conn, "fraud_case", case_id)
        require_status(case, "fraud_case", ("open", "investigating"),
                       "close")
        if closed_on.isoformat() < str(case["opened_on"]):
            raise ValidationError("a case cannot close before it opened",
                                  code="closed_before_opened")
        return apply(conn, "fraud_case", case_id, actor, status=outcome,
                     closed_on=closed_on.isoformat(), outcome_note=note)


def place_hold(conn: sqlite3.Connection, *, actor: str, customer_id: int,
               kind: str, reason: str, placed_on: date,
               expires_on: date,
               fraud_case_id: int | None = None) -> Record:
    """Place a time-boxed hold; one live hold per kind per customer."""
    if kind not in HOLD_KINDS:
        raise ValidationError(f"unknown hold kind {kind!r}",
                              code="bad_hold_kind")
    reason = require_text(reason, "a hold states its grounds",
                          code="blank_hold_reason")
    if expires_on < placed_on:
        raise ValidationError("a hold cannot expire before it is placed",
                              code="hold_expires_before_placed")
    with transaction(conn):
        load(conn, "customer", customer_id)
        if fraud_case_id is not None:
            case = load(conn, "fraud_case", fraud_case_id)
            if as_int(case, "customer_id") != customer_id:
                raise StateError(f"case {fraud_case_id} is not about "
                                 f"customer {customer_id}",
                                 code="case_customer_mismatch")
        live = conn.execute(
            "SELECT id FROM account_holds WHERE customer_id = ?"
            " AND kind = ? AND status = 'active'",
            (customer_id, kind)).fetchone()
        if live is not None:
            raise StateError(f"customer {customer_id} already has a live "
                             f"{kind} hold {live['id']}",
                             code="hold_already_active")
        return insert(conn, "account_hold", actor,
                      customer_id=customer_id,
                      fraud_case_id=fraud_case_id, kind=kind,
                      status="active", reason=reason,
                      placed_on=placed_on.isoformat(),
                      expires_on=expires_on.isoformat())


def release_hold(conn: sqlite3.Connection, hold_id: int, *, actor: str,
                 released_on: date, reason: str) -> Record:
    """Release a hold early, with grounds recorded."""
    grounds = require_text(reason, "releasing a hold states why",
                           code="blank_release")
    with transaction(conn):
        hold = load(conn, "account_hold", hold_id)
        require_status(hold, "account_hold", ("active",), "release")
        return apply(conn, "account_hold", hold_id, actor,
                     status="released",
                     released_on=released_on.isoformat(),
                     release_reason=grounds)


def sweep_holds(conn: sqlite3.Connection, *, actor: str,
                today: date) -> Record:
    """Expire active holds whose expiry date has passed."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM account_holds WHERE status = 'active'"
            " AND expires_on < ? ORDER BY id",
            (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "account_hold", int(row["id"]), actor,
                  status="expired")
        return {"today": today.isoformat(), "expired": len(rows),
                "hold_ids": [int(row["id"]) for row in rows]}


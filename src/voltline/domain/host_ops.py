"""Host operations: revenue-share statements from real sessions.

A statement is arithmetic over the site's completed sessions in
the period: gross takings, the host's basis-point share, and a
top-up to the monthly floor prorated by days when the share
falls short. Payouts settle an issued statement in parts; the
statement flips to paid only when recorded payouts cover it,
and reversing a payout reopens exactly the amount reversed.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    checked_period,
    grouped_counts,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, load_in_status, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.money import bps_of, round_ratio
from voltline.specs_host import PAYOUT_METHODS
from voltline.store import Record, transaction


def draft_agreement(conn: sqlite3.Connection, *, actor: str, site_id: int,
                    host_name: str, revenue_share_bps: int,
                    starts_on: date, ends_on: date,
                    minimum_monthly_cents: int = 0,
                    payment_terms_days: int = 30,
                    host_email: str | None = None) -> Record:
    """Draft a revenue-share agreement for a site's host."""
    host_name = require_text(host_name, "an agreement names its host",
                             code="blank_host_name")
    refuse_when(not (0 <= revenue_share_bps <= 10000),
                f"share {revenue_share_bps} bps sits outside 0..10000", code="bad_share_bps",
                error=ValidationError)
    refuse_when(minimum_monthly_cents < 0 or not (0 <= payment_terms_days <= 180),
                "minimum and payment terms must be sane", code="bad_agreement_terms",
                error=ValidationError)
    refuse_when(ends_on <= starts_on,
                f"agreement ends {ends_on} no later than it starts {starts_on}",
                code="bad_agreement_term", error=ValidationError)
    return create_child(conn, actor, "host_agreement", "site", site_id, "site_id", status="draft",
                host_name=host_name, host_email=host_email, revenue_share_bps=revenue_share_bps,
                minimum_monthly_cents=minimum_monthly_cents, starts_on=starts_on.isoformat(),
                ends_on=ends_on.isoformat(), payment_terms_days=payment_terms_days)


def activate_agreement(conn: sqlite3.Connection, agreement_id: int, *, actor: str) -> Record:
    """Activate an agreement; one active host per site at a time."""
    with transaction(conn):
        agreement = load_in_status(conn, "host_agreement", agreement_id, ("draft", "suspended"),
                    f"cannot activate host_agreement {agreement_id} while it is" " {status}"
                    " (allowed: draft, suspended)", code="invalid_state")
        clash = conn.execute(
            "SELECT id FROM host_agreements WHERE site_id = ?"
            " AND status = 'active' AND id != ?"
            " AND starts_on <= ? AND ends_on >= ?", (as_int(agreement, "site_id"), agreement_id,
             as_str(agreement, "ends_on"),
             as_str(agreement, "starts_on"))).fetchone()
        if clash is not None:
            raise StateError(f"agreement {clash['id']} already pays this "
                             "site's host for an overlapping term",
                             code="host_agreement_overlap")
        return apply(conn, "host_agreement", agreement_id, actor, status="active")


def suspend_agreement(conn: sqlite3.Connection, agreement_id: int, *,
                      actor: str, reason: str) -> Record:
    """Suspend an active agreement while a dispute is sorted out."""
    require_text(reason, "suspending an agreement states why",
                 code="blank_suspension")
    with transaction(conn):
        load_in_status(conn, "host_agreement", agreement_id, ("active",),
                    f"cannot suspend host_agreement {agreement_id} while it is" " {status}"
                    " (allowed: active)", code="invalid_state")
        return apply(conn, "host_agreement", agreement_id, actor, status="suspended")


def end_agreement(conn: sqlite3.Connection, agreement_id: int, *,
                  actor: str, ended_on: date, reason: str) -> Record:
    """End an agreement early, with the grounds recorded."""
    grounds = require_text(reason, "ending an agreement states why",
                           code="blank_ending")
    with transaction(conn):
        agreement = load_in_status(conn, "host_agreement", agreement_id,
                    ("draft", "active", "suspended"),
                    f"cannot end host_agreement {agreement_id} while it is" " {status} (allowed:"
                    " draft, active, suspended)", code="invalid_state")
        refuse_when(ended_on.isoformat() < as_str(agreement, "starts_on"),
                    "an agreement cannot end before it starts", code="ended_before_start",
                    error=ValidationError)
        return apply(conn, "host_agreement", agreement_id, actor,
                     status="ended", ended_on=ended_on.isoformat(),
                     ended_reason=grounds)


def generate_statement(conn: sqlite3.Connection, agreement_id: int, *,
                       actor: str, period_start: date, period_end: date) -> Record:
    """Compute one period's host share from completed sessions."""
    checked_period(period_start, period_end)
    with transaction(conn):
        agreement = load_in_status(conn, "host_agreement", agreement_id, ("active", "suspended"),
                    f"cannot generate statements for host_agreement {agreement_id} while it"
                    " is" " {status} (allowed: active, suspended)", code="invalid_state")
        if period_start.isoformat() < as_str(agreement, "starts_on") \
                or period_end.isoformat() > as_str(agreement, "ends_on"):
            raise ValidationError(
                f"period {period_start}..{period_end} sits outside the "
                f"agreement term {agreement['starts_on']}.."
                f"{agreement['ends_on']}", code="period_outside_agreement")
        overlap = conn.execute(
            "SELECT id FROM host_statements WHERE host_agreement_id = ?"
            " AND period_start <= ? AND period_end >= ?", (agreement_id, period_end.isoformat(),
             period_start.isoformat())).fetchone()
        if overlap is not None:
            raise StateError(f"statement {overlap['id']} already covers "
                             "part of this period",
                             code="statement_overlap")
        takings = conn.execute(
            "SELECT COUNT(*) AS sessions," " COALESCE(SUM(s.amount_cents), 0) AS gross"
            " FROM sessions s JOIN connectors c ON c.id = s.connector_id"
            " JOIN charge_points cp ON cp.id = c.charge_point_id"
            " WHERE cp.site_id = ? AND s.status = 'completed'"
            " AND substr(s.started_at, 1, 10) >= ?" " AND substr(s.started_at, 1, 10) <= ?",
            (as_int(agreement, "site_id"), period_start.isoformat(),
             period_end.isoformat())).fetchone()
        gross = int(takings["gross"])
        share = bps_of(gross, as_int(agreement, "revenue_share_bps"))
        period_days = (period_end - period_start).days + 1
        floor = round_ratio(
            as_int(agreement, "minimum_monthly_cents") * period_days, 30)
        topup = max(0, floor - share)
        return insert(conn, "host_statement", actor,
                      host_agreement_id=agreement_id, status="draft",
                      period_start=period_start.isoformat(), period_end=period_end.isoformat(),
                      session_count=int(takings["sessions"]),
                      gross_cents=gross, share_cents=share,
                      minimum_topup_cents=topup,
                      total_cents=share + topup)


def issue_statement(conn: sqlite3.Connection, statement_id: int, *, actor: str) -> Record:
    """Issue a draft statement; due date follows payment terms."""
    with transaction(conn):
        statement = load_in_status(conn, "host_statement", statement_id, ("draft",),
                    f"cannot issue host_statement {statement_id} while it is" " {status} (allowed:"
                    " draft)", code="invalid_state")
        agreement = load(conn, "host_agreement",
                         as_int(statement, "host_agreement_id"))
        due = date.fromisoformat(as_str(statement, "period_end")) + timedelta(
            days=as_int(agreement, "payment_terms_days"))
        return apply(conn, "host_statement", statement_id, actor,
                     status="issued", due_on=due.isoformat())


def dispute_statement(conn: sqlite3.Connection, statement_id: int, *,
                      actor: str, reason: str) -> Record:
    """Mark an issued statement disputed by the host."""
    grounds = require_text(reason, "a dispute states what is contested",
                           code="blank_dispute")
    with transaction(conn):
        load_in_status(conn, "host_statement", statement_id, ("issued",),
                    f"cannot dispute host_statement {statement_id} while it is" " {status}"
                    " (allowed: issued)", code="invalid_state")
        return apply(conn, "host_statement", statement_id, actor,
                     status="disputed", dispute_reason=grounds)


def resolve_statement_dispute(conn: sqlite3.Connection, statement_id: int, *, actor: str) -> Record:
    """Return a disputed statement to issued, payable again."""
    with transaction(conn):
        load_in_status(conn, "host_statement", statement_id, ("disputed",),
                    f"cannot resolve the dispute on host_statement {statement_id} while it"
                    " is" " {status} (allowed: disputed)", code="invalid_state")
        return apply(conn, "host_statement", statement_id, actor,
                     status="issued", dispute_reason=None)


def record_payout(conn: sqlite3.Connection, statement_id: int, *,
                  actor: str, amount_cents: int, paid_on: date,
                  method: str, reference: str | None = None) -> Record:
    """Pay part or all of an issued statement, never more than owed."""
    refuse_when(amount_cents <= 0, "a payout must be positive", code="bad_payout_amount",
                error=ValidationError)
    require_choice(method, PAYOUT_METHODS, "payout method", code="bad_payout_method")
    with transaction(conn):
        statement = load_in_status(conn, "host_statement", statement_id, ("issued",),
                    f"cannot pay host_statement {statement_id} while it is" " {status} (allowed:"
                    " issued)", code="invalid_state")
        outstanding = as_int(statement, "total_cents") \
            - as_int(statement, "paid_cents")
        refuse_when(amount_cents > outstanding,
                    f"payout {amount_cents} exceeds the {outstanding} cents outstanding on"
                    f" statement {statement_id}", code="payout_exceeds_owed")
        payout = insert(conn, "host_payout", actor,
                        host_statement_id=statement_id, status="recorded",
                        amount_cents=amount_cents, paid_on=paid_on.isoformat(), method=method,
                        reference=reference)
        paid_total = as_int(statement, "paid_cents") + amount_cents
        apply(conn, "host_statement", statement_id, actor,
              paid_cents=paid_total,
              status="paid" if paid_total == as_int(statement, "total_cents")
              else "issued")
        return payout


def reverse_payout(conn: sqlite3.Connection, payout_id: int, *, actor: str, reason: str) -> Record:
    """Reverse a payout, reopening the statement amount it covered."""
    grounds = require_text(reason, "reversing a payout states why",
                           code="blank_reversal")
    with transaction(conn):
        payout = load_in_status(conn, "host_payout", payout_id, ("recorded",),
                    f"cannot reverse host_payout {payout_id} while it is" " {status} (allowed:"
                    " recorded)", code="invalid_state")
        statement = load(conn, "host_statement",
                         as_int(payout, "host_statement_id"))
        reversed_payout = apply(conn, "host_payout", payout_id, actor,
                                status="reversed",
                                reversed_reason=grounds)
        apply(conn, "host_statement", as_int(payout, "host_statement_id"),
              actor, status="issued",
              paid_cents=as_int(statement, "paid_cents")
              - as_int(payout, "amount_cents"))
        return reversed_payout


def host_summary(conn: sqlite3.Connection, agreement_id: int, today: date) -> Record:
    """One agreement's position: statements, owed and paid to date."""
    agreement = load(conn, "host_agreement", agreement_id)
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(total_cents) AS total,"
        " SUM(paid_cents) AS paid,"
        " SUM(CASE WHEN status = 'issued' AND due_on IS NOT NULL"
        " AND due_on < ? THEN 1 ELSE 0 END) AS overdue"
        " FROM host_statements WHERE host_agreement_id = ?"
        " GROUP BY status", (today.isoformat(), agreement_id)).fetchall()
    owed = sum(int(row["total"]) - int(row["paid"]) for row in rows
               if row["status"] in ("issued", "disputed"))
    return {"agreement_id": agreement_id,
            "host_name": as_str(agreement, "host_name"),
            "site_id": as_int(agreement, "site_id"),
            "status": as_str(agreement, "status"),
            "revenue_share_bps": as_int(agreement,
                                        "revenue_share_bps"),
            "statements": rows_total(rows),
            "by_status": grouped_counts(rows),
            "total_cents": rows_sum(rows, "total"),
            "paid_cents": rows_sum(rows, "paid"), "outstanding_cents": owed,
            "overdue_statements": rows_sum(rows, "overdue"), "today": today.isoformat()}


def statements_due(conn: sqlite3.Connection, today: date, *, within_days: int = 14) -> Record:
    """Issued statements due soon or overdue, oldest due first."""
    statement_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT hs.id, hs.due_on, hs.total_cents, hs.paid_cents,"
        " ha.host_name, s.code AS site_code FROM host_statements hs"
        " JOIN host_agreements ha ON ha.id = hs.host_agreement_id"
        " JOIN sites s ON s.id = ha.site_id"
        " WHERE hs.status = 'issued' AND hs.due_on <= ?"
        " ORDER BY hs.due_on, hs.id", (statement_horizon.isoformat(),)).fetchall()
    due = [{"statement_id": int(row["id"]), "host_name": row["host_name"],
            "site_code": row["site_code"], "due_on": str(row["due_on"]),
            "outstanding_cents": int(row["total_cents"])
            - int(row["paid_cents"]),
            "overdue": str(row["due_on"]) < today.isoformat()} for row in rows]
    return {**horizon_window(today, within_days), "due": due, "due_count": len(due),
            "outstanding_cents": sum(entry["outstanding_cents"]
                                     for entry in due)}


def host_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Host share burden for statements whose period ends in range."""
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(gross_cents) AS gross,"
        " SUM(share_cents) AS share,"
        " SUM(minimum_topup_cents) AS topup,"
        " SUM(total_cents) AS total, SUM(paid_cents) AS paid,"
        " SUM(session_count) AS sessions FROM host_statements"
        " WHERE period_end >= ? AND period_end <= ? GROUP BY status",
        (start.isoformat(), end.isoformat())).fetchall()
    gross = rows_sum(rows, "gross")
    total = rows_sum(rows, "total")
    return {"period": checked_period(start, end), "statements": rows_total(rows),
            "by_status": grouped_counts(rows),
            "sessions": rows_sum(rows, "sessions"),
            "gross_cents": gross, "share_cents": rows_sum(rows, "share"),
            "minimum_topup_cents": rows_sum(rows, "topup"), "total_cents": total,
            "paid_cents": rows_sum(rows, "paid"),
            "effective_share_permille": permille_of(total, gross)
            if gross else None}

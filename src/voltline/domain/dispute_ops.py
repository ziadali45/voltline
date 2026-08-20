"""Payment dispute operations: open, evidence, accept, resolve.

Money moves exactly once, at the outcome that claws it back:
accepting or losing a dispute raises the customer's balance by
the disputed amount plus the processor fee, reduces a linked
invoice's paid total by the amount, and marks the payment
refunded when the dispute returns it in full. Winning changes
no balances — the payment stood. The disputed amount can never
exceed what remains of the payment after processed refunds, so
a refund and a chargeback cannot return the same money twice.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_opt_int,
    as_str,
    horizon_after,
    insert,
    load,
    period_pair,
    permille_of,
    require_positive_cents,
    require_status,
    require_text,
)
from voltline.domain.family import load_in_status, period_trend, refuse_invalid, refuse_when
from voltline.errors import ConflictError, StateError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, parse_ts, period_bounds, resolve_moment

_OPEN_STATUSES = ("opened", "under_review")
_DEFAULT_EVIDENCE_DAYS = 7


def _processed_refunds(conn: sqlite3.Connection, payment_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM refunds"
        " WHERE payment_id = ? AND status = 'processed'",
        (payment_id,),
    ).fetchone()
    return int(row["total"])


def open_dispute(
    conn: sqlite3.Connection,
    *,
    actor: str,
    payment_id: int,
    reason: str,
    opened_at: datetime,
    amount_cents: int | None = None,
    fee_cents: int = 0,
    evidence_due_at: datetime | None = None,
    processor_reference: str | None = None,
) -> Record:
    """Open a chargeback against a completed payment.

    The amount defaults to the payment's remaining value after
    processed refunds. One open dispute per payment: a second
    processor case on the same payment is a duplicate to merge,
    not a second clawback. The evidence deadline defaults to
    seven days after opening and must lie after it.
    """
    refuse_invalid(fee_cents < 0, "dispute fee must not be negative", code="bad_fee")
    due = evidence_due_at or opened_at + timedelta(days=_DEFAULT_EVIDENCE_DAYS)
    refuse_invalid(
        due <= opened_at, "evidence deadline must be after opening", code="bad_evidence_deadline"
    )
    with transaction(conn):
        payment = load_in_status(conn, "payment", payment_id, ("completed",), verb="dispute")
        remaining = as_int(payment, "amount_cents") - _processed_refunds(conn, payment_id)
        amount = remaining if amount_cents is None else amount_cents
        require_positive_cents(amount, "dispute amount")
        refuse_when(
            amount > remaining,
            f"dispute amount {amount} exceeds the {remaining} remaining on payment {payment_id}",
            code="dispute_exceeds_payment",
            error=ConflictError,
        )
        existing = conn.execute(
            "SELECT id FROM payment_disputes WHERE payment_id = ?"
            " AND status IN ('opened', 'under_review')",
            (payment_id,),
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"payment {payment_id} already has open dispute {int(existing['id'])}",
                code="dispute_already_open",
            )
        if processor_reference is not None:
            duplicate = conn.execute(
                "SELECT id FROM payment_disputes WHERE processor_reference = ?",
                (processor_reference,),
            ).fetchone()
            if duplicate is not None:
                raise ConflictError(
                    f"processor reference {processor_reference!r} already"
                    f" names dispute {int(duplicate['id'])}",
                    code="dispute_reference",
                )
        return insert(
            conn,
            "payment_dispute",
            actor,
            payment_id=payment_id,
            customer_id=as_int(payment, "customer_id"),
            reason=reason,
            status="opened",
            amount_cents=amount,
            fee_cents=fee_cents,
            opened_at=format_ts(opened_at),
            evidence_due_at=format_ts(due),
            processor_reference=processor_reference,
        )


def submit_evidence(
    conn: sqlite3.Connection,
    dispute_id: int,
    *,
    actor: str,
    kind: str,
    reference: str,
    submitted_at: datetime | None = None,
    note: str | None = None,
) -> Record:
    """Add one evidence item before the processor deadline."""
    moment = resolve_moment(submitted_at)
    reference = require_text(
        reference, "evidence reference must not be blank", code="blank_evidence_reference"
    )
    with transaction(conn):
        dispute = load(conn, "payment_dispute", dispute_id)
        require_status(dispute, "payment_dispute", _OPEN_STATUSES, "submit evidence for")
        if moment > parse_ts(as_str(dispute, "evidence_due_at")):
            raise StateError(
                f"evidence for dispute {dispute_id} was due {as_str(dispute, 'evidence_due_at')}",
                code="evidence_deadline_passed",
            )
        return insert(
            conn,
            "dispute_evidence",
            actor,
            payment_dispute_id=dispute_id,
            kind=kind,
            reference=reference.strip(),
            submitted_at=format_ts(moment),
            note=note,
        )


def mark_under_review(conn: sqlite3.Connection, dispute_id: int, *, actor: str) -> Record:
    """Send an opened dispute to the processor with its evidence.

    Review without evidence is a foregone loss, so at least one
    submitted item is required before the case can move.
    """
    with transaction(conn):
        load_in_status(conn, "payment_dispute", dispute_id, ("opened",), verb="send to review")
        evidence = conn.execute(
            "SELECT COUNT(*) AS n FROM dispute_evidence WHERE payment_dispute_id = ?", (dispute_id,)
        ).fetchone()
        refuse_when(
            not int(evidence["n"]),
            f"dispute {dispute_id} has no evidence to review",
            code="dispute_without_evidence",
        )
        return apply(conn, "payment_dispute", dispute_id, actor, status="under_review")


def _claw_back(conn: sqlite3.Connection, actor: str, dispute: Record) -> None:
    """Reverse the disputed money: balance, invoice and payment.

    The fee is the network's cost, charged to the customer's
    balance with the amount; only the amount reduces what a
    linked invoice recorded as paid, mirroring refund handling.
    """
    amount = as_int(dispute, "amount_cents")
    fee = as_int(dispute, "fee_cents")
    customer_id = as_int(dispute, "customer_id")
    clawback_customer = load(conn, "customer", customer_id)
    apply(
        conn,
        "customer",
        customer_id,
        actor,
        balance_cents=as_int(clawback_customer, "balance_cents") + amount + fee,
    )
    payment = load(conn, "payment", as_int(dispute, "payment_id"))
    invoice_id = as_opt_int(payment, "invoice_id")
    if invoice_id is not None:
        invoice = load(conn, "invoice", invoice_id)
        reduced_paid = as_int(invoice, "paid_cents") - amount
        if reduced_paid < 0:
            raise ConflictError(
                f"dispute {as_int(dispute, 'id')} exceeds what invoice"
                f" {invoice_id} recorded as paid",
                code="dispute_exceeds_invoice_paid",
            )
        reopened = "issued" if as_str(invoice, "status") == "paid" else as_str(invoice, "status")
        apply(conn, "invoice", invoice_id, actor, paid_cents=reduced_paid, status=reopened)
    returned = _processed_refunds(conn, as_int(payment, "id")) + amount
    if returned >= as_int(payment, "amount_cents"):
        apply(conn, "payment", as_int(payment, "id"), actor, status="refunded")


def accept_dispute(
    conn: sqlite3.Connection,
    dispute_id: int,
    *,
    actor: str,
    at: datetime | None = None,
    outcome_reason: str | None = None,
) -> Record:
    """Accept the chargeback without contesting it; money claws back."""
    accepted_at = resolve_moment(at)
    with transaction(conn):
        dispute = load(conn, "payment_dispute", dispute_id)
        require_status(dispute, "payment_dispute", _OPEN_STATUSES, "accept")
        _claw_back(conn, actor, dispute)
        return apply(
            conn,
            "payment_dispute",
            dispute_id,
            actor,
            status="accepted",
            resolved_at=format_ts(accepted_at),
            outcome_reason=outcome_reason or "accepted without contest",
        )


def resolve_dispute(
    conn: sqlite3.Connection,
    dispute_id: int,
    *,
    actor: str,
    outcome: str,
    at: datetime | None = None,
    outcome_reason: str | None = None,
) -> Record:
    """Record the processor's decision on a dispute under review.

    Won leaves every balance untouched; lost claws the amount
    and fee back exactly as accepting would have.
    """
    refuse_invalid(
        outcome not in ("won", "lost"),
        f"dispute outcome must be won or lost, not {outcome!r}",
        code="bad_dispute_outcome",
    )
    resolved_at = resolve_moment(at)
    with transaction(conn):
        dispute = load_in_status(
            conn, "payment_dispute", dispute_id, ("under_review",), verb="resolve"
        )
        if outcome == "lost":
            _claw_back(conn, actor, dispute)
        return apply(
            conn,
            "payment_dispute",
            dispute_id,
            actor,
            status=outcome,
            resolved_at=format_ts(resolved_at),
            outcome_reason=outcome_reason,
        )


def dispute_deadlines(
    conn: sqlite3.Connection, at: datetime | None = None, *, within_days: int = 3
) -> Record:
    """Open disputes whose evidence deadline is near or passed.

    Ordered by deadline so the most urgent case is first; each
    row carries its evidence count, because a case with nothing
    submitted needs work before one already bundled.
    """
    deadline_at = resolve_moment(at)
    horizon = horizon_after(deadline_at, within_days)
    rows = conn.execute(
        "SELECT d.id, d.payment_id, d.customer_id, d.amount_cents,"
        " d.evidence_due_at, d.status,"
        " (SELECT COUNT(*) FROM dispute_evidence e"
        "  WHERE e.payment_dispute_id = d.id) AS evidence_items"
        " FROM payment_disputes d"
        " WHERE d.status IN ('opened', 'under_review')"
        " AND d.evidence_due_at <= ?"
        " ORDER BY d.evidence_due_at, d.id",
        (format_ts(horizon),),
    ).fetchall()
    deadlines: list[Record] = []
    for row in rows:
        due = parse_ts(str(row["evidence_due_at"]))
        deadlines.append(
            {
                "dispute_id": int(row["id"]),
                "payment_id": int(row["payment_id"]),
                "customer_id": int(row["customer_id"]),
                "amount_cents": int(row["amount_cents"]),
                "status": str(row["status"]),
                "evidence_due_at": str(row["evidence_due_at"]),
                "evidence_items": int(row["evidence_items"]),
                "overdue": due < deadline_at,
                "hours_remaining": int((due - deadline_at).total_seconds() // 3600),
            }
        )
    return {
        "at": format_ts(deadline_at),
        "within_days": within_days,
        "deadlines": deadlines,
        "overdue": sum(1 for item in deadlines if item["overdue"]),
        "amount_at_risk_cents": sum(as_int(item, "amount_cents") for item in deadlines),
    }


def dispute_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Dispute outcomes for cases opened in a period.

    Win rate counts only decided contests (won against lost);
    accepted cases are reported separately because they were a
    choice, not a processor decision.
    """
    bounds = period_bounds(start, end)
    rows = conn.execute(
        "SELECT status, COUNT(*) AS cases,"
        " COALESCE(SUM(amount_cents), 0) AS amount,"
        " COALESCE(SUM(fee_cents), 0) AS fees"
        " FROM payment_disputes"
        " WHERE opened_at >= ? AND opened_at < ? GROUP BY status",
        bounds,
    ).fetchall()
    by_status: dict[str, Record] = {}
    for row in rows:
        by_status[str(row["status"])] = {
            "cases": int(row["cases"]),
            "amount_cents": int(row["amount"]),
            "fee_cents": int(row["fees"]),
        }

    def cases(status: str) -> int:
        entry = by_status.get(status)
        return as_int(entry, "cases") if entry is not None else 0

    def amount(status: str) -> int:
        entry = by_status.get(status)
        return as_int(entry, "amount_cents") if entry is not None else 0

    decided = cases("won") + cases("lost")
    return {
        "period": period_pair(start, end),
        "by_status": by_status,
        "opened_cases": sum(as_int(entry, "cases") for entry in by_status.values()),
        "open_amount_cents": sum(amount(status) for status in _OPEN_STATUSES),
        "decided_cases": decided,
        "win_permille": (permille_of(cases("won"), decided) if decided else None),
    }


def customer_dispute_history(conn: sqlite3.Connection, customer_id: int) -> Record:
    """One customer's dispute record and a repeat-risk flag.

    The flag is a prompt for review, not a sanction: two lost
    contests or three simultaneously open cases mark an account
    whose payments keep reversing.
    """
    disputing_customer = load(conn, "customer", customer_id)
    rows = conn.execute(
        "SELECT status, COUNT(*) AS cases,"
        " COALESCE(SUM(amount_cents), 0) AS amount"
        " FROM payment_disputes WHERE customer_id = ? GROUP BY status",
        (as_int(disputing_customer, "id"),),
    ).fetchall()
    by_status = {
        str(row["status"]): {"cases": int(row["cases"]), "amount_cents": int(row["amount"])}
        for row in rows
    }
    open_cases = sum(by_status.get(status, {"cases": 0})["cases"] for status in _OPEN_STATUSES)
    lost_cases = by_status.get("lost", {"cases": 0})["cases"]
    return {
        "customer_id": customer_id,
        "by_status": by_status,
        "open_cases": open_cases,
        "lost_cases": lost_cases,
        "open_amount_cents": sum(
            by_status.get(status, {"amount_cents": 0})["amount_cents"] for status in _OPEN_STATUSES
        ),
        "repeat_risk": lost_cases >= 2 or open_cases >= 3,
    }


def dispute_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Dispute trend against the previous equal period.

    The dispute metrics for ``start``..``end`` beside the equal
    window before it, one delta per dispute metric.
    """
    return period_trend(conn, start, end, dispute_report)

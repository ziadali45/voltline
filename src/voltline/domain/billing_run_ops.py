"""Billing-run operations: stored methods, collection attempts, retries.

Collection outcomes arrive from the payment gateway; this
module records them faithfully and drives what happens next.
A success becomes a real payment against the invoice in the
same transaction (balance and invoice paid amount move
together), a failure climbs a retry ladder of one, three and
seven days and then exhausts, and an invoice settled by other
means between run creation and attempt is skipped rather than
collected twice. A success recorded against an expired method
refuses outright: the gateway cannot have taken that money,
so the record would be fiction.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta

from voltline.domain import invoicing
from voltline.domain.common import (
    apply,
    as_int,
    as_opt_int,
    as_str,
    checked_period,
    count_by,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_text,
)
from voltline.domain.family import period_trend, refuse_invalid, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import UTC

_RETRY_BACKOFF_DAYS = (1, 3, 7)
_GATEWAY_METHOD = {"card": "card", "bank_account": "bank_transfer", "wallet": "wallet"}
_TERMINAL_ITEM = ("collected", "exhausted", "skipped_no_method", "skipped_paid")


def _method_expired(method: Record, on: date) -> bool:
    if method["expiry_month"] is None or method["expiry_year"] is None:
        return False
    return (as_int(method, "expiry_year"), as_int(method, "expiry_month")) < (on.year, on.month)


def register_method(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    kind: str,
    last4: str,
    token_reference: str,
    on: date,
    brand: str | None = None,
    expiry_month: int | None = None,
    expiry_year: int | None = None,
    make_default: bool = False,
) -> Record:
    """Store a tokenised method; the first active method becomes default."""
    token_reference = require_text(
        token_reference, "a stored method needs its gateway token reference", code="blank_token"
    )
    refuse_invalid(
        len(last4) != 4 or not last4.isdigit(),
        "last4 must be exactly the four digits a customer recognises, nothing more",
        code="bad_last4",
    )
    if kind == "card" and (expiry_month is None or expiry_year is None):
        raise ValidationError(
            "a stored card needs its expiry month and year", code="missing_expiry"
        )
    if expiry_month is not None and not 1 <= expiry_month <= 12:
        raise ValidationError("expiry_month must be 1..12", code="bad_expiry")
    with transaction(conn):
        method_customer = load(conn, "customer", customer_id)
        refuse_when(
            as_str(method_customer, "status") == "closed",
            f"customer {customer_id} is closed; no new payment methods",
            code="customer_closed",
        )
        refuse_if_exists(
            conn,
            "SELECT id FROM payment_method_records WHERE token_reference = ?",
            (token_reference,),
            "token already stored as method {id}",
            code="token_taken",
        )
        candidate: Record = {"expiry_month": expiry_month, "expiry_year": expiry_year}
        if _method_expired(candidate, on):
            raise ValidationError(
                "that method expired before today; storing it only schedules a failed collection",
                code="method_already_expired",
            )
        existing_default = conn.execute(
            "SELECT id FROM payment_method_records WHERE customer_id = ?"
            " AND status = 'active' AND is_default = 1",
            (customer_id,),
        ).fetchone()
        becomes_default = make_default or existing_default is None
        if becomes_default:
            conn.execute(
                "UPDATE payment_method_records SET is_default = 0 WHERE customer_id = ?",
                (customer_id,),
            )
        return insert(
            conn,
            "payment_method_record",
            actor,
            customer_id=customer_id,
            kind=kind,
            brand=brand,
            last4=last4,
            expiry_month=expiry_month,
            expiry_year=expiry_year,
            token_reference=token_reference,
            status="active",
            is_default=becomes_default,
        )


def set_default_method(conn: sqlite3.Connection, method_id: int, *, actor: str) -> Record:
    """Make one active method the customer's collection default."""
    with transaction(conn):
        method = load(conn, "payment_method_record", method_id)
        if as_str(method, "status") != "active":
            raise StateError(
                f"method {method_id} is {method['status']}; only an "
                "active method collects by default",
                code="method_not_active",
            )
        conn.execute(
            "UPDATE payment_method_records SET is_default = 0 WHERE customer_id = ?",
            (as_int(method, "customer_id"),),
        )
        return apply(conn, "payment_method_record", method_id, actor, is_default=True)


def revoke_method(conn: sqlite3.Connection, method_id: int, *, actor: str) -> Record:
    """Revoke a stored method, promoting the next active one to default."""
    with transaction(conn):
        method = load(conn, "payment_method_record", method_id)
        refuse_when(
            as_str(method, "status") == "revoked",
            f"method {method_id} is already revoked",
            code="method_revoked",
        )
        was_default = bool(method["is_default"])
        revoked = apply(
            conn, "payment_method_record", method_id, actor, status="revoked", is_default=False
        )
        promoted = None
        if was_default:
            successor = conn.execute(
                "SELECT id FROM payment_method_records WHERE customer_id = ?"
                " AND status = 'active' ORDER BY id LIMIT 1",
                (as_int(method, "customer_id"),),
            ).fetchone()
            if successor is not None:
                promoted = int(successor["id"])
                apply(conn, "payment_method_record", promoted, actor, is_default=True)
        return {"method": revoked, "promoted_default_id": promoted}


def expiring_methods(conn: sqlite3.Connection, today: date, *, within_days: int = 60) -> Record:
    """Active cards expiring soon, default methods first."""
    card_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT id, customer_id, kind, brand, last4, expiry_month, expiry_year,"
        " is_default FROM payment_method_records WHERE status = 'active'"
        " AND expiry_year IS NOT NULL ORDER BY is_default DESC, expiry_year,"
        " expiry_month, id"
    ).fetchall()
    expiring: list[Record] = []
    for row in rows:
        year, month = int(row["expiry_year"]), int(row["expiry_month"])
        month_end = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
        if today <= month_end <= card_horizon:
            expiring.append(
                {
                    "method_id": int(row["id"]),
                    "customer_id": int(row["customer_id"]),
                    "kind": str(row["kind"]),
                    "brand": row["brand"],
                    "last4": str(row["last4"]),
                    "expires_end_of": month_end.isoformat(),
                    "is_default": bool(row["is_default"]),
                }
            )
    return {
        **horizon_window(today, within_days),
        "methods": expiring,
        "expiring_count": len(expiring),
        "defaults_expiring": sum(1 for m in expiring if m["is_default"]),
    }


def create_billing_run(
    conn: sqlite3.Connection, *, actor: str, period_start: date, period_end: date
) -> Record:
    """Snapshot invoices due in the period plus older arrears as run items.

    Each item binds the customer's current default method; an
    invoice whose customer has none is skipped with that reason
    on the item, visible in the run instead of silently absent.
    """
    refuse_invalid(
        period_end < period_start, "billing period ends before it starts", code="bad_period"
    )
    with transaction(conn):
        overlapping = conn.execute(
            "SELECT id FROM billing_runs WHERE status IN ('draft', 'collecting')"
            " AND period_start <= ? AND period_end >= ?",
            (period_end.isoformat(), period_start.isoformat()),
        ).fetchone()
        if overlapping is not None:
            raise StateError(
                f"billing run {overlapping['id']} already covers that period and has not completed",
                code="run_overlap",
            )
        run = insert(
            conn,
            "billing_run",
            actor,
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(),
            status="draft",
        )
        invoices = conn.execute(
            "SELECT i.id, i.customer_id, i.total_cents, i.paid_cents,"
            " (SELECT pm.id FROM payment_method_records pm"
            "  WHERE pm.customer_id = i.customer_id AND pm.status = 'active'"
            "  AND pm.is_default = 1) AS method_id"
            " FROM invoices i WHERE i.status IN ('issued', 'overdue')"
            " AND i.total_cents > i.paid_cents"
            " AND (i.due_on IS NULL OR i.due_on <= ?) ORDER BY i.due_on, i.id",
            (period_end.isoformat(),),
        ).fetchall()
        for invoice in invoices:
            outstanding = int(invoice["total_cents"]) - int(invoice["paid_cents"])
            insert(
                conn,
                "billing_run_item",
                actor,
                billing_run_id=as_int(run, "id"),
                invoice_id=int(invoice["id"]),
                payment_method_record_id=invoice["method_id"],
                amount_cents=outstanding,
                status="pending" if invoice["method_id"] else "skipped_no_method",
            )
        apply(conn, "billing_run", as_int(run, "id"), actor, items_total=len(invoices))
        return load(conn, "billing_run", as_int(run, "id"))


def start_billing_run(conn: sqlite3.Connection, run_id: int, *, actor: str) -> Record:
    """Open a drafted run for collection attempts."""
    with transaction(conn):
        run = load(conn, "billing_run", run_id)
        if as_str(run, "status") != "draft":
            raise StateError(
                f"billing run {run_id} is {run['status']}, not a draft", code="run_not_draft"
            )
        return apply(conn, "billing_run", run_id, actor, status="collecting")


def _refresh_run(conn: sqlite3.Connection, run_id: int, actor: str, on: date) -> Record:
    items = conn.execute(
        "SELECT status, amount_cents FROM billing_run_items WHERE billing_run_id = ?", (run_id,)
    ).fetchall()
    collected = [row for row in items if row["status"] == "collected"]
    failed = [row for row in items if row["status"] == "exhausted"]
    finished = all(row["status"] in _TERMINAL_ITEM for row in items)
    run_values: dict[str, object] = {
        "collected_count": len(collected),
        "collected_cents": sum(int(row["amount_cents"]) for row in collected),
        "failed_count": len(failed),
    }
    if finished:
        run_values["status"] = "completed"
        run_values["completed_on"] = on.isoformat()
    return apply(conn, "billing_run", run_id, actor, **run_values)


def attempt_collection(
    conn: sqlite3.Connection,
    item_id: int,
    *,
    actor: str,
    outcome: str,
    on: date,
    failure_reason: str | None = None,
) -> Record:
    """Record one gateway attempt against a run item.

    Success pays the invoice through the ordinary payment path;
    failure schedules the next retry or exhausts the ladder.
    An invoice already settled elsewhere is skipped, and a
    success against an expired or revoked method refuses.
    """
    refuse_invalid(
        outcome not in ("success", "failure"),
        f"outcome must be success or failure, not {outcome!r}",
        code="bad_outcome",
    )
    if outcome == "failure":
        failure_reason = require_text(
            failure_reason or "",
            "a failed attempt needs the gateway's reason",
            code="blank_failure_reason",
        )
    with transaction(conn):
        item = load(conn, "billing_run_item", item_id)
        run_id = as_int(item, "billing_run_id")
        run = load(conn, "billing_run", run_id)
        if as_str(run, "status") != "collecting":
            raise StateError(
                f"billing run {run_id} is {run['status']}; attempts happen while it collects",
                code="run_not_collecting",
            )
        if as_str(item, "status") not in ("pending", "retry_scheduled"):
            raise StateError(
                f"item {item_id} is {item['status']} and takes no further attempts",
                code="item_closed",
            )
        retry_on = item["next_retry_on"]
        if retry_on is not None and on.isoformat() < str(retry_on):
            raise StateError(
                f"item {item_id} retries from {retry_on}; attempting "
                f"on {on} breaks the ladder spacing",
                code="retry_too_early",
            )
        invoice = load(conn, "invoice", as_int(item, "invoice_id"))
        outstanding = as_int(invoice, "total_cents") - as_int(invoice, "paid_cents")
        attempts = as_int(item, "attempts") + 1
        if outstanding <= 0 or as_str(invoice, "status") == "paid":
            apply(
                conn,
                "billing_run_item",
                item_id,
                actor,
                status="skipped_paid",
                attempts=attempts,
                next_retry_on=None,
            )
            refreshed = _refresh_run(conn, run_id, actor, on)
            return {
                "item_id": item_id,
                "outcome": "skipped_paid",
                "run_status": as_str(refreshed, "status"),
            }
        method_id = as_opt_int(item, "payment_method_record_id")
        method = load(conn, "payment_method_record", method_id) if method_id is not None else None
        if outcome == "success":
            if (
                method is None
                or as_str(method, "status") != "active"
                or _method_expired(method, on)
            ):
                raise StateError(
                    "a successful collection cannot come from a missing, "
                    "revoked or expired payment method",
                    code="success_without_live_method",
                )
            amount = min(as_int(item, "amount_cents"), outstanding)
            payment = invoicing.record_payment(
                conn,
                actor=actor,
                customer_id=as_int(invoice, "customer_id"),
                amount_cents=amount,
                method=_GATEWAY_METHOD[as_str(method, "kind")],
                invoice_id=as_int(invoice, "id"),
                reference=f"billing-run-{run_id}-item-{item_id}",
                received_at=datetime.combine(on, time(12, 0), tzinfo=UTC),
            )
            apply(
                conn,
                "billing_run_item",
                item_id,
                actor,
                status="collected",
                attempts=attempts,
                amount_cents=amount,
                payment_id=as_int(payment, "id"),
                next_retry_on=None,
                failure_reason=None,
            )
            refreshed = _refresh_run(conn, run_id, actor, on)
            return {
                "item_id": item_id,
                "outcome": "collected",
                "amount_cents": amount,
                "payment_id": as_int(payment, "id"),
                "run_status": as_str(refreshed, "status"),
            }
        if attempts > len(_RETRY_BACKOFF_DAYS):
            apply(
                conn,
                "billing_run_item",
                item_id,
                actor,
                status="exhausted",
                attempts=attempts,
                next_retry_on=None,
                failure_reason=failure_reason,
            )
            refreshed = _refresh_run(conn, run_id, actor, on)
            return {
                "item_id": item_id,
                "outcome": "exhausted",
                "attempts": attempts,
                "run_status": as_str(refreshed, "status"),
            }
        next_retry = on + timedelta(days=_RETRY_BACKOFF_DAYS[attempts - 1])
        apply(
            conn,
            "billing_run_item",
            item_id,
            actor,
            status="retry_scheduled",
            attempts=attempts,
            next_retry_on=next_retry.isoformat(),
            failure_reason=failure_reason,
        )
        refreshed = _refresh_run(conn, run_id, actor, on)
        return {
            "item_id": item_id,
            "outcome": "retry_scheduled",
            "attempts": attempts,
            "next_retry_on": next_retry.isoformat(),
            "run_status": as_str(refreshed, "status"),
        }


def due_retries(conn: sqlite3.Connection, today: date) -> Record:
    """Retry-scheduled items whose ladder spacing has elapsed."""
    rows = conn.execute(
        "SELECT bri.id, bri.billing_run_id, bri.invoice_id, bri.amount_cents,"
        " bri.attempts, bri.next_retry_on, bri.failure_reason"
        " FROM billing_run_items bri JOIN billing_runs br"
        " ON br.id = bri.billing_run_id"
        " WHERE bri.status = 'retry_scheduled' AND bri.next_retry_on <= ?"
        " AND br.status = 'collecting' ORDER BY bri.next_retry_on, bri.id",
        (today.isoformat(),),
    ).fetchall()
    items: list[Record] = [
        {
            "item_id": int(row["id"]),
            "run_id": int(row["billing_run_id"]),
            "invoice_id": int(row["invoice_id"]),
            "amount_cents": int(row["amount_cents"]),
            "attempts": int(row["attempts"]),
            "next_retry_on": str(row["next_retry_on"]),
            "failure_reason": row["failure_reason"],
        }
        for row in rows
    ]
    return {
        "today": today.isoformat(),
        "due_retries": items,
        "due_count": len(items),
        "amount_at_risk_cents": sum(as_int(item, "amount_cents") for item in items),
    }


def billing_run_summary(conn: sqlite3.Connection, run_id: int) -> Record:
    """One run with item outcomes and collection rate by value."""
    run = load(conn, "billing_run", run_id)
    rows = conn.execute(
        "SELECT id, invoice_id, amount_cents, status, attempts, failure_reason"
        " FROM billing_run_items WHERE billing_run_id = ? ORDER BY id",
        (run_id,),
    ).fetchall()
    by_status = count_by(row["status"] for row in rows)
    due_value = collected_value = 0
    items: list[Record] = []
    for row in rows:
        due_value += int(row["amount_cents"])
        if row["status"] == "collected":
            collected_value += int(row["amount_cents"])
        items.append(
            {
                "item_id": int(row["id"]),
                "invoice_id": int(row["invoice_id"]),
                "amount_cents": int(row["amount_cents"]),
                "status": str(row["status"]),
                "attempts": int(row["attempts"]),
                "failure_reason": row["failure_reason"],
            }
        )
    return {
        "run": run,
        "items": items,
        "by_status": by_status,
        "due_value_cents": due_value,
        "collected_value_cents": collected_value,
        "collection_permille": permille_of(collected_value, due_value) if due_value else None,
    }


def collection_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Runs starting in a period: collection rate and failure reasons."""
    runs = conn.execute(
        "SELECT id, status, collected_cents, collected_count, failed_count,"
        " items_total FROM billing_runs"
        " WHERE period_start >= ? AND period_start <= ?",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    failures = conn.execute(
        "SELECT bri.failure_reason, COUNT(*) AS n FROM billing_run_items bri"
        " JOIN billing_runs br ON br.id = bri.billing_run_id"
        " WHERE br.period_start >= ? AND br.period_start <= ?"
        " AND bri.failure_reason IS NOT NULL"
        " GROUP BY bri.failure_reason ORDER BY n DESC",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    items = conn.execute(
        "SELECT bri.status, COALESCE(SUM(bri.amount_cents), 0) AS value"
        " FROM billing_run_items bri JOIN billing_runs br"
        " ON br.id = bri.billing_run_id"
        " WHERE br.period_start >= ? AND br.period_start <= ?"
        " GROUP BY bri.status",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    due_value = sum(int(row["value"]) for row in items)
    collected_value = sum(int(row["value"]) for row in items if row["status"] == "collected")
    return {
        "period": checked_period(start, end),
        "runs": len(runs),
        "completed_runs": sum(1 for row in runs if row["status"] == "completed"),
        "items": sum(int(row["items_total"]) for row in runs),
        "collected_cents": sum(int(row["collected_cents"]) for row in runs),
        "collected_count": sum(int(row["collected_count"]) for row in runs),
        "exhausted_count": sum(int(row["failed_count"]) for row in runs),
        "collection_permille": permille_of(collected_value, due_value) if due_value else None,
        "failure_reasons": {str(row["failure_reason"]): int(row["n"]) for row in failures},
    }


def collection_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Collection trend against the previous equal period.

    The collection metrics for ``start``..``end`` beside the equal
    window before it, one delta per collection metric.
    """
    return period_trend(conn, start, end, collection_report)

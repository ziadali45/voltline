"""Lease operations: activation, rent schedule, breaks, arrears.

Activating a lease generates its rent schedule from the
frequency and term, so every instalment exists as a row
before it is due; a rent review reprices only instalments
not yet due, never history. Serving notice checks the break
date and notice window arithmetically — a break missed by a
week is five more years of rent, and the refusal says so
with dates.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import apply, as_int, as_str, insert, load, permille_of, require_text
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.store import Record, transaction
from voltline.timeutil import add_months, require_period

_FREQUENCY_MONTHS = {"monthly": 1, "quarterly": 3, "annual": 12}


def draft_lease(conn: sqlite3.Connection, *, actor: str, site_id: int,
                landlord: str, lease_reference: str, starts_on: date,
                ends_on: date, rent_cents: int, rent_frequency: str,
                break_on: date | None = None, notice_days: int = 90,
                deposit_cents: int = 0,
                permitted_use: str | None = None) -> Record:
    """Draft a site lease; overlapping live leases refuse at activation."""
    landlord = require_text(landlord, "a lease needs its landlord",
                            code="blank_landlord")
    lease_reference = require_text(lease_reference,
                                   "a lease needs its reference",
                                   code="blank_lease_reference")
    if ends_on <= starts_on:
        raise ValidationError(f"lease ends {ends_on} no later than it starts "
                              f"{starts_on}", code="bad_lease_term")
    if rent_frequency not in _FREQUENCY_MONTHS:
        raise ValidationError(f"rent frequency must be monthly, quarterly or "
                              f"annual, not {rent_frequency!r}",
                              code="bad_rent_frequency")
    if rent_cents < 0 or deposit_cents < 0:
        raise ValidationError("rent and deposit must not be negative",
                              code="bad_rent")
    if break_on is not None and not starts_on < break_on < ends_on:
        raise ValidationError(f"break date {break_on} sits outside the term "
                              f"{starts_on}..{ends_on}", code="bad_break_date")
    with transaction(conn):
        load(conn, "site", site_id)
        clash = conn.execute(
            "SELECT id FROM site_leases WHERE lease_reference = ?",
            (lease_reference,)).fetchone()
        if clash is not None:
            raise StateError(f"lease reference {lease_reference} already exists "
                             f"as lease {clash['id']}", code="lease_taken")
        return insert(conn, "site_lease", actor, site_id=site_id,
                      landlord=landlord, lease_reference=lease_reference,
                      status="draft", starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat(), rent_cents=rent_cents,
                      rent_frequency=rent_frequency,
                      break_on=break_on.isoformat() if break_on else None,
                      notice_days=notice_days, deposit_cents=deposit_cents,
                      permitted_use=permitted_use)


def _schedule(conn: sqlite3.Connection, lease: Record, actor: str) -> int:
    """Generate rent instalments across the term at the current rent."""
    months = _FREQUENCY_MONTHS[as_str(lease, "rent_frequency")]
    start = date.fromisoformat(as_str(lease, "starts_on"))
    end = date.fromisoformat(as_str(lease, "ends_on"))
    rent = as_int(lease, "rent_cents")
    created = 0
    period_start = start
    while period_start < end:
        period_end = min(add_months(period_start, months) - timedelta(days=1),
                         end - timedelta(days=1))
        # A short final period is pro-rated by days, rounded half-up.
        full_end = add_months(period_start, months) - timedelta(days=1)
        if period_end < full_end:
            span = (full_end - period_start).days + 1
            actual = (period_end - period_start).days + 1
            amount = round_ratio(rent * actual, span)
        else:
            amount = rent
        insert(conn, "lease_payment", actor, site_lease_id=as_int(lease, "id"),
               status="due", period_start=period_start.isoformat(),
               period_end=period_end.isoformat(),
               due_on=period_start.isoformat(), amount_cents=amount)
        created += 1
        period_start = add_months(period_start, months)
    return created


def activate_lease(conn: sqlite3.Connection, lease_id: int, *,
                   actor: str) -> Record:
    """Activate a drafted lease and generate its rent schedule."""
    with transaction(conn):
        lease = load(conn, "site_lease", lease_id)
        if as_str(lease, "status") != "draft":
            raise StateError(f"lease {lease_id} is {lease['status']}, not a draft",
                             code="lease_not_draft")
        overlap = conn.execute(
            "SELECT id, lease_reference FROM site_leases WHERE site_id = ?"
            " AND id != ? AND status IN ('active', 'notice_served')"
            " AND starts_on < ? AND ends_on > ?",
            (as_int(lease, "site_id"), lease_id, as_str(lease, "ends_on"),
             as_str(lease, "starts_on"))).fetchone()
        if overlap is not None:
            raise StateError(
                f"site {lease['site_id']} already sits under live lease "
                f"{overlap['lease_reference']} overlapping this term; two "
                "landlords cannot both hold the same ground",
                code="lease_overlap")
        activated = apply(conn, "site_lease", lease_id, actor, status="active")
        instalments = _schedule(conn, activated, actor)
        return {"lease": activated, "instalments_created": instalments,
                "total_rent_cents": conn.execute(
                    "SELECT COALESCE(SUM(amount_cents), 0) AS n"
                    " FROM lease_payments WHERE site_lease_id = ?",
                    (lease_id,)).fetchone()["n"]}


def record_rent_review(conn: sqlite3.Connection, lease_id: int, *,
                       actor: str, kind: str, effective_on: date,
                       new_rent_cents: int, basis: str) -> Record:
    """Apply a rent review, repricing instalments not yet due."""
    basis = require_text(basis, "a rent review states its basis",
                         code="blank_review_basis")
    if kind not in ("index", "market", "fixed_uplift"):
        raise ValidationError(f"unknown review kind {kind!r}",
                              code="bad_review_kind")
    if new_rent_cents < 0:
        raise ValidationError("reviewed rent must not be negative",
                              code="bad_rent")
    with transaction(conn):
        lease = load(conn, "site_lease", lease_id)
        if as_str(lease, "status") not in ("active", "notice_served"):
            raise StateError(f"lease {lease_id} is {lease['status']}; reviews "
                             "apply to live leases", code="lease_not_live")
        if not as_str(lease, "starts_on") <= effective_on.isoformat() \
                < as_str(lease, "ends_on"):
            raise ValidationError(f"review effective {effective_on} sits outside "
                                  "the term", code="review_outside_term")
        previous = as_int(lease, "rent_cents")
        if new_rent_cents == previous:
            raise ValidationError("a review that changes nothing records no "
                                  "review", code="review_unchanged")
        review = insert(
            conn, "rent_review", actor, site_lease_id=lease_id, kind=kind,
            effective_on=effective_on.isoformat(),
            previous_rent_cents=previous, new_rent_cents=new_rent_cents,
            change_bps=(round_ratio((new_rent_cents - previous) * 10_000,
                                    previous) if previous else None),
            basis=basis)
        apply(conn, "site_lease", lease_id, actor, rent_cents=new_rent_cents)
        repriced = conn.execute(
            "UPDATE lease_payments SET amount_cents = ?"
            " WHERE site_lease_id = ? AND status = 'due' AND due_on >= ?",
            (new_rent_cents, lease_id, effective_on.isoformat())).rowcount
        return {"review": review, "instalments_repriced": repriced,
                "change_cents": new_rent_cents - previous}


def pay_rent(conn: sqlite3.Connection, payment_id: int, *, actor: str,
             paid_on: date, payment_reference: str) -> Record:
    """Mark a rent instalment paid, late if after its due date."""
    payment_reference = require_text(payment_reference,
                                     "rent payment needs its reference",
                                     code="blank_payment_reference")
    with transaction(conn):
        payment = load(conn, "lease_payment", payment_id)
        if as_str(payment, "status") not in ("due", "late"):
            raise StateError(f"instalment {payment_id} is {payment['status']}; "
                             "only due rent is paid", code="rent_not_due")
        if paid_on.isoformat() < as_str(payment, "period_start"):
            raise ValidationError("rent paid before its period starts is a "
                                  "deposit, not an instalment",
                                  code="paid_before_period")
        return apply(conn, "lease_payment", payment_id, actor, status="paid",
                     paid_on=paid_on.isoformat(),
                     payment_reference=payment_reference)


def waive_rent(conn: sqlite3.Connection, payment_id: int, *, actor: str,
               reason: str) -> Record:
    """Waive a due instalment with the landlord's grounds recorded."""
    reason = require_text(reason, "waiving rent needs its grounds",
                          code="blank_waiver")
    with transaction(conn):
        payment = load(conn, "lease_payment", payment_id)
        if as_str(payment, "status") not in ("due", "late"):
            raise StateError(f"instalment {payment_id} is {payment['status']}; "
                             "only due rent is waived", code="rent_not_due")
        return apply(conn, "lease_payment", payment_id, actor, status="waived",
                     waived_reason=reason)


def sweep_late_rent(conn: sqlite3.Connection, *, actor: str,
                    today: date) -> Record:
    """Flag due instalments past their due date as late."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM lease_payments WHERE status = 'due' AND due_on < ?",
            (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "lease_payment", int(row["id"]), actor, status="late")
        return {"today": today.isoformat(), "marked_late": len(rows)}


def serve_notice(conn: sqlite3.Connection, lease_id: int, *, actor: str,
                 served_on: date, use_break: bool = False) -> Record:
    """Serve notice to end at the break or at term, checking the window."""
    with transaction(conn):
        lease = load(conn, "site_lease", lease_id)
        if as_str(lease, "status") != "active":
            raise StateError(f"lease {lease_id} is {lease['status']}; notice "
                             "serves on an active lease", code="lease_not_active")
        notice_days = as_int(lease, "notice_days")
        if use_break:
            if lease["break_on"] is None:
                raise StateError(f"lease {lease_id} has no break clause",
                                 code="no_break_clause")
            end_date = date.fromisoformat(as_str(lease, "break_on"))
        else:
            end_date = date.fromisoformat(as_str(lease, "ends_on"))
        latest = end_date - timedelta(days=notice_days)
        if served_on > latest:
            raise StateError(
                f"notice for {end_date} needed serving by {latest} "
                f"({notice_days} days); serving on {served_on} misses it and "
                "the lease runs on", code="notice_too_late")
        updated = apply(conn, "site_lease", lease_id, actor,
                        status="notice_served",
                        notice_served_on=served_on.isoformat())
        return {"lease": updated, "ends_on": end_date.isoformat(),
                "notice_deadline": latest.isoformat(),
                "days_to_spare": (latest - served_on).days}


def end_lease(conn: sqlite3.Connection, lease_id: int, *, actor: str,
              ended_on: date, reason: str) -> Record:
    """Close a lease at its end, refusing while rent is still owed."""
    reason = require_text(reason, "ending a lease states why",
                          code="blank_end_reason")
    with transaction(conn):
        lease = load(conn, "site_lease", lease_id)
        if as_str(lease, "status") not in ("active", "notice_served"):
            raise StateError(f"lease {lease_id} is {lease['status']}; only a "
                             "live lease ends", code="lease_not_live")
        owed = conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(amount_cents), 0) AS total"
            " FROM lease_payments WHERE site_lease_id = ?"
            " AND status IN ('due', 'late') AND due_on <= ?",
            (lease_id, ended_on.isoformat())).fetchone()
        if int(owed["n"]):
            raise StateError(
                f"lease {lease_id} still owes {owed['total']} cents across "
                f"{owed['n']} instalment(s) due by {ended_on}; settle or "
                "waive them first", code="rent_outstanding")
        return apply(conn, "site_lease", lease_id, actor, status="ended",
                     ended_on=ended_on.isoformat(), end_reason=reason)


def lease_summary(conn: sqlite3.Connection, lease_id: int,
                  today: date) -> Record:
    """One lease: rent position, next instalment, break countdown."""
    lease = load(conn, "site_lease", lease_id)
    totals = conn.execute(
        "SELECT status, COUNT(*) AS n, COALESCE(SUM(amount_cents), 0) AS total"
        " FROM lease_payments WHERE site_lease_id = ? GROUP BY status",
        (lease_id,)).fetchall()
    by_status = {str(row["status"]): {"count": int(row["n"]),
                                      "cents": int(row["total"])}
                 for row in totals}
    next_due = conn.execute(
        "SELECT id, due_on, amount_cents FROM lease_payments"
        " WHERE site_lease_id = ? AND status IN ('due', 'late')"
        " ORDER BY due_on, id LIMIT 1", (lease_id,)).fetchone()
    break_on = lease["break_on"]
    notice_deadline = None
    if break_on is not None:
        notice_deadline = (date.fromisoformat(str(break_on))
                           - timedelta(days=as_int(lease, "notice_days"))
                           ).isoformat()
    paid = by_status.get("paid", {"cents": 0})["cents"]
    scheduled = sum(entry["cents"] for entry in by_status.values())
    return {"lease": lease, "payments_by_status": by_status,
            "paid_permille_of_schedule": permille_of(paid, scheduled)
            if scheduled else None,
            "next_due": ({"payment_id": int(next_due["id"]),
                          "due_on": str(next_due["due_on"]),
                          "amount_cents": int(next_due["amount_cents"])}
                         if next_due is not None else None),
            "break_on": break_on, "break_notice_deadline": notice_deadline,
            "term_days_remaining": (date.fromisoformat(as_str(lease, "ends_on"))
                                    - today).days}


def lease_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Rent committed, paid and late across leases in a period."""
    require_period(start, end)
    payments = conn.execute(
        "SELECT lp.status, lp.amount_cents, sl.landlord FROM lease_payments lp"
        " JOIN site_leases sl ON sl.id = lp.site_lease_id"
        " WHERE lp.due_on >= ? AND lp.due_on <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    by_status: dict[str, dict[str, int]] = {}
    by_landlord: dict[str, int] = {}
    for row in payments:
        entry = by_status.setdefault(str(row["status"]),
                                     {"count": 0, "cents": 0})
        entry["count"] += 1
        entry["cents"] += int(row["amount_cents"])
        by_landlord[str(row["landlord"])] = \
            by_landlord.get(str(row["landlord"]), 0) + int(row["amount_cents"])
    breaks = conn.execute(
        "SELECT id, lease_reference, break_on, notice_days FROM site_leases"
        " WHERE status = 'active' AND break_on IS NOT NULL"
        " AND break_on >= ? AND break_on <= ? ORDER BY break_on",
        (start.isoformat(), end.isoformat())).fetchall()
    return {"period": [start.isoformat(), end.isoformat()],
            "instalments_due": len(payments), "by_status": by_status,
            "rent_by_landlord_cents": by_landlord,
            "breaks_in_period": [{
                "lease_id": int(row["id"]),
                "lease_reference": str(row["lease_reference"]),
                "break_on": str(row["break_on"]),
                "notice_deadline": (date.fromisoformat(str(row["break_on"]))
                                    - timedelta(days=int(row["notice_days"]))
                                    ).isoformat()} for row in breaks]}

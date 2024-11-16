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

from voltline.domain.common import apply, as_int, as_str, insert, load, require_text
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.store import Record, transaction
from voltline.timeutil import add_months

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



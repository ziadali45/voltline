"""Tax operations: dated rates and filings from charged tax.

Rates are looked up by the date of supply, never by today's
rate, so recomputing last quarter after a rate change gives
last quarter's answer. A filing aggregates the tax component
already charged on completed sessions at sites in the
jurisdiction's country; amending a filed return records why
instead of quietly rewriting it.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    checked_period,
    count_by,
    horizon_after,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.money import bps_of
from voltline.specs_tax import FILING_FREQUENCIES, TAX_CATEGORIES
from voltline.store import Record, transaction


def register_jurisdiction(conn: sqlite3.Connection, *, actor: str,
                          code: str, name: str, country_code: str,
                          filing_frequency: str, filing_due_days: int = 30,
                          registration_number: str | None = None) -> Record:
    """Register a tax jurisdiction and its filing cadence."""
    code = require_text(code, "a jurisdiction carries its code",
                        code="blank_jurisdiction_code").upper()
    name = require_text(name, "a jurisdiction carries its name",
                        code="blank_jurisdiction_name")
    country = require_text(country_code, "a jurisdiction names its country",
                           code="blank_country_code").upper()
    if len(country) != 2 or not country.isalpha():
        raise ValidationError(f"country code {country_code!r} is not a "
                              "two-letter code", code="bad_country_code")
    if filing_frequency not in FILING_FREQUENCIES:
        raise ValidationError(f"unknown filing frequency "
                              f"{filing_frequency!r}",
                              code="bad_filing_frequency")
    if not 0 <= filing_due_days <= 180:
        raise ValidationError("filing due days sit outside 0..180",
                              code="bad_filing_due_days")
    with transaction(conn):
        refuse_if_exists(
            conn, "SELECT id FROM tax_jurisdictions WHERE code = ?", (code,),
            f"jurisdiction code {code} already exists as jurisdiction {{id}}",
            code="jurisdiction_code_taken")
        return insert(conn, "tax_jurisdiction", actor, code=code, name=name,
                      country_code=country, status="active",
                      filing_frequency=filing_frequency,
                      filing_due_days=filing_due_days,
                      registration_number=registration_number)


def set_jurisdiction_status(conn: sqlite3.Connection, jurisdiction_id: int, *,
                            actor: str, active: bool) -> Record:
    """Activate or deactivate a jurisdiction for new filings."""
    with transaction(conn):
        jurisdiction = load(conn, "tax_jurisdiction", jurisdiction_id)
        target = "active" if active else "inactive"
        if as_str(jurisdiction, "status") == target:
            raise StateError(f"jurisdiction {jurisdiction_id} is already "
                             f"{target}", code="jurisdiction_unchanged")
        return apply(conn, "tax_jurisdiction", jurisdiction_id, actor,
                     status=target)


def add_rate(conn: sqlite3.Connection, jurisdiction_id: int, *,
             actor: str, category: str, rate_bps: int, starts_on: date,
             ends_on: date | None = None,
             legal_reference: str | None = None) -> Record:
    """Add a dated category rate; windows for a category never overlap."""
    if category not in TAX_CATEGORIES:
        raise ValidationError(f"unknown tax category {category!r}",
                              code="bad_tax_category")
    if not 0 <= rate_bps <= 10_000:
        raise ValidationError(f"rate {rate_bps} bps sits outside 0..10000",
                              code="bad_rate_bps")
    if category in ("zero", "exempt") and rate_bps != 0:
        raise ValidationError(f"a {category} category carries no rate",
                              code="category_rate_mismatch")
    if ends_on is not None and ends_on < starts_on:
        raise ValidationError("a rate cannot end before it starts",
                              code="rate_ends_before_start")
    with transaction(conn):
        load(conn, "tax_jurisdiction", jurisdiction_id)
        overlap = conn.execute(
            "SELECT id FROM tax_rates WHERE tax_jurisdiction_id = ?"
            " AND category = ? AND status = 'active'"
            " AND starts_on <= ? AND (ends_on IS NULL OR ends_on >= ?)",
            (jurisdiction_id, category,
             (ends_on or date(9999, 12, 31)).isoformat(),
             starts_on.isoformat())).fetchone()
        if overlap is not None:
            raise StateError(f"rate {overlap['id']} already covers "
                             f"{category} for part of this window",
                             code="rate_overlap")
        return insert(conn, "tax_rate", actor,
                      tax_jurisdiction_id=jurisdiction_id, status="active",
                      category=category, rate_bps=rate_bps,
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat() if ends_on else None,
                      legal_reference=legal_reference)


def end_rate(conn: sqlite3.Connection, rate_id: int, *, actor: str,
             ends_on: date) -> Record:
    """End a rate window, for example when a successor rate begins."""
    with transaction(conn):
        rate = load(conn, "tax_rate", rate_id)
        require_status(rate, "tax_rate", ("active",), "end")
        if ends_on.isoformat() < as_str(rate, "starts_on"):
            raise ValidationError("a rate cannot end before it starts",
                                  code="rate_ends_before_start")
        return apply(conn, "tax_rate", rate_id, actor, status="ended",
                     ends_on=ends_on.isoformat())


def rate_for(conn: sqlite3.Connection, jurisdiction_id: int, *,
             category: str, on: date) -> Record:
    """The rate in force for a category on a date, or a refusal."""
    if category not in TAX_CATEGORIES:
        raise ValidationError(f"unknown tax category {category!r}",
                              code="bad_tax_category")
    jurisdiction = load(conn, "tax_jurisdiction", jurisdiction_id)
    row = conn.execute(
        "SELECT id, rate_bps, starts_on, ends_on, legal_reference"
        " FROM tax_rates WHERE tax_jurisdiction_id = ? AND category = ?"
        " AND starts_on <= ? AND (ends_on IS NULL OR ends_on >= ?)"
        " ORDER BY starts_on DESC LIMIT 1",
        (jurisdiction_id, category, on.isoformat(),
         on.isoformat())).fetchone()
    if row is None:
        raise StateError(f"no {category} rate in "
                         f"{jurisdiction['code']} on {on}",
                         code="rate_not_in_force")
    return {"jurisdiction_id": jurisdiction_id,
            "jurisdiction_code": as_str(jurisdiction, "code"),
            "category": category, "on": on.isoformat(),
            "rate_id": int(row["id"]), "rate_bps": int(row["rate_bps"]),
            "starts_on": str(row["starts_on"]), "ends_on": row["ends_on"],
            "legal_reference": row["legal_reference"]}


def compute_tax(conn: sqlite3.Connection, jurisdiction_id: int, *,
                category: str, on: date, taxable_cents: int) -> Record:
    """Tax on an amount at the rate in force on the supply date."""
    if taxable_cents < 0:
        raise ValidationError("taxable amount must not be negative",
                              code="bad_taxable_amount")
    rate = rate_for(conn, jurisdiction_id, category=category, on=on)
    tax = bps_of(taxable_cents, as_int(rate, "rate_bps"))
    return {**rate, "taxable_cents": taxable_cents, "tax_cents": tax,
            "gross_cents": taxable_cents + tax}


def prepare_filing(conn: sqlite3.Connection, jurisdiction_id: int, *,
                   actor: str, period_start: date,
                   period_end: date) -> Record:
    """Aggregate charged tax on sessions in the jurisdiction."""
    checked_period(period_start, period_end)
    with transaction(conn):
        jurisdiction = load(conn, "tax_jurisdiction", jurisdiction_id)
        require_status(jurisdiction, "tax_jurisdiction", ("active",),
                       "prepare filings for")
        overlap = conn.execute(
            "SELECT id FROM tax_filings WHERE tax_jurisdiction_id = ?"
            " AND period_start <= ? AND period_end >= ?",
            (jurisdiction_id, period_end.isoformat(),
             period_start.isoformat())).fetchone()
        if overlap is not None:
            raise StateError(f"filing {overlap['id']} already covers part "
                             "of this period", code="filing_overlap")
        charged = conn.execute(
            "SELECT COUNT(*) AS sessions,"
            " COALESCE(SUM(s.amount_cents - s.tax_cents), 0) AS taxable,"
            " COALESCE(SUM(s.tax_cents), 0) AS tax"
            " FROM sessions s JOIN connectors c ON c.id = s.connector_id"
            " JOIN charge_points cp ON cp.id = c.charge_point_id"
            " JOIN sites site ON site.id = cp.site_id"
            " WHERE site.country_code = ? AND s.status = 'completed'"
            " AND substr(s.started_at, 1, 10) >= ?"
            " AND substr(s.started_at, 1, 10) <= ?",
            (as_str(jurisdiction, "country_code"),
             period_start.isoformat(), period_end.isoformat())).fetchone()
        due = period_end + timedelta(
            days=as_int(jurisdiction, "filing_due_days"))
        return insert(conn, "tax_filing", actor,
                      tax_jurisdiction_id=jurisdiction_id, status="draft",
                      period_start=period_start.isoformat(),
                      period_end=period_end.isoformat(),
                      session_count=int(charged["sessions"]),
                      taxable_cents=int(charged["taxable"]),
                      tax_cents=int(charged["tax"]), due_on=due.isoformat())


def file_filing(conn: sqlite3.Connection, filing_id: int, *, actor: str,
                filing_reference: str, filed_on: date) -> Record:
    """Submit a draft filing, recording the authority's reference."""
    reference = require_text(filing_reference,
                             "a filed return carries its reference",
                             code="blank_filing_reference")
    with transaction(conn):
        filing = load(conn, "tax_filing", filing_id)
        require_status(filing, "tax_filing", ("draft", "amended"), "file")
        if filed_on.isoformat() < as_str(filing, "period_end"):
            raise ValidationError("a return cannot be filed before its "
                                  "period ends", code="filed_before_period_end")
        return apply(conn, "tax_filing", filing_id, actor, status="filed",
                     filing_reference=reference,
                     filed_on=filed_on.isoformat())


def pay_filing(conn: sqlite3.Connection, filing_id: int, *, actor: str,
               amount_cents: int, paid_on: date) -> Record:
    """Pay a filed return in full; part-payment is not filing."""
    with transaction(conn):
        filing = load(conn, "tax_filing", filing_id)
        require_status(filing, "tax_filing", ("filed",), "pay")
        owed = as_int(filing, "tax_cents")
        if amount_cents != owed:
            raise StateError(f"filing {filing_id} owes {owed} cents, not "
                             f"{amount_cents}; pay the filed amount",
                             code="filing_amount_mismatch")
        return apply(conn, "tax_filing", filing_id, actor, status="paid",
                     paid_on=paid_on.isoformat())


def amend_filing(conn: sqlite3.Connection, filing_id: int, *, actor: str,
                 reason: str) -> Record:
    """Mark a filed return amended, with the grounds recorded."""
    grounds = require_text(reason, "amending a return states why",
                           code="blank_amendment")
    with transaction(conn):
        filing = load(conn, "tax_filing", filing_id)
        require_status(filing, "tax_filing", ("filed", "paid"), "amend")
        return apply(conn, "tax_filing", filing_id, actor, status="amended",
                     amendment_reason=grounds)


def jurisdiction_summary(conn: sqlite3.Connection, jurisdiction_id: int,
                         today: date) -> Record:
    """One jurisdiction: current rates, filings and tax outstanding."""
    jurisdiction = load(conn, "tax_jurisdiction", jurisdiction_id)
    rates = conn.execute(
        "SELECT category, rate_bps FROM tax_rates"
        " WHERE tax_jurisdiction_id = ? AND starts_on <= ?"
        " AND (ends_on IS NULL OR ends_on >= ?) ORDER BY category",
        (jurisdiction_id, today.isoformat(), today.isoformat())).fetchall()
    filings = conn.execute(
        "SELECT status, tax_cents, due_on FROM tax_filings"
        " WHERE tax_jurisdiction_id = ?", (jurisdiction_id,)).fetchall()
    return {"jurisdiction_id": jurisdiction_id,
            "code": as_str(jurisdiction, "code"),
            "country_code": as_str(jurisdiction, "country_code"),
            "filing_frequency": as_str(jurisdiction, "filing_frequency"),
            "today": today.isoformat(),
            "current_rates_bps": {str(row["category"]): int(row["rate_bps"])
                                  for row in rates},
            "filings": len(filings),
            "by_status": count_by(row["status"] for row in filings),
            "tax_outstanding_cents": sum(
                int(row["tax_cents"]) for row in filings
                if row["status"] == "filed"),
            "overdue_filings": sum(
                1 for row in filings if row["status"] in ("draft", "filed")
                and row["due_on"] is not None
                and str(row["due_on"]) < today.isoformat())}


def filings_due(conn: sqlite3.Connection, today: date, *,
                within_days: int = 30) -> Record:
    """Draft and filed returns due soon or overdue, oldest first."""
    horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT tf.id, tf.status, tf.due_on, tf.tax_cents, tj.code"
        " FROM tax_filings tf"
        " JOIN tax_jurisdictions tj ON tj.id = tf.tax_jurisdiction_id"
        " WHERE tf.status IN ('draft', 'filed') AND tf.due_on <= ?"
        " ORDER BY tf.due_on, tf.id", (horizon.isoformat(),)).fetchall()
    due = [{"filing_id": int(row["id"]), "jurisdiction": row["code"],
            "status": str(row["status"]), "due_on": str(row["due_on"]),
            "tax_cents": int(row["tax_cents"]),
            "overdue": str(row["due_on"]) < today.isoformat()}
           for row in rows]
    return {"today": today.isoformat(), "within_days": within_days,
            "due": due, "due_count": len(due),
            "tax_cents": sum(entry["tax_cents"] for entry in due)}


def tax_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Filed tax burden for periods ending in the range."""
    period = checked_period(start, end)
    rows = conn.execute(
        "SELECT status, session_count, taxable_cents, tax_cents"
        " FROM tax_filings WHERE period_end >= ? AND period_end <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    taxable = sum(int(row["taxable_cents"]) for row in rows)
    tax = sum(int(row["tax_cents"]) for row in rows)
    return {"period": period, "filings": len(rows),
            "by_status": count_by(row["status"] for row in rows),
            "sessions": sum(int(row["session_count"]) for row in rows),
            "taxable_cents": taxable, "tax_cents": tax,
            "effective_rate_permille": permille_of(tax, taxable)
            if taxable else None}

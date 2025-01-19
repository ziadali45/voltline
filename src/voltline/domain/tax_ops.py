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
from datetime import date

from voltline.domain.common import (
    apply,
    as_str,
    insert,
    load,
    refuse_if_exists,
    require_text,
)
from voltline.errors import StateError, ValidationError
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


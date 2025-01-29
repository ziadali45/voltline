"""Carbon operations: dated factors, session emissions, offsets.

Emissions are computed from the factor in force on the session
date for the site's country, in grams so small sessions do not
round to nothing. Offset kilograms move purchased -> retired
inside one transaction; reversing a retirement moves them back
and records why, so the balance always reconciles.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_str,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_carbon import FACTOR_SOURCES
from voltline.store import Record, transaction


def _country(value: str) -> str:
    country = require_text(value, "a country code is required",
                           code="blank_country_code").upper()
    if len(country) != 2 or not country.isalpha():
        raise ValidationError(f"country code {value!r} is not two letters",
                              code="bad_country_code")
    return country


def register_factor(conn: sqlite3.Connection, *, actor: str,
                    country_code: str, source: str,
                    grams_co2e_per_kwh: int, starts_on: date,
                    ends_on: date | None = None,
                    reference: str | None = None) -> Record:
    """Register a dated emission factor; windows never overlap."""
    country = _country(country_code)
    if source not in FACTOR_SOURCES:
        raise ValidationError(f"unknown factor source {source!r}",
                              code="bad_factor_source")
    if not 0 <= grams_co2e_per_kwh <= 5000:
        raise ValidationError("grams per kWh sits outside 0..5000",
                              code="bad_factor_grams")
    if ends_on is not None and ends_on < starts_on:
        raise ValidationError("a factor cannot end before it starts",
                              code="factor_ends_before_start")
    with transaction(conn):
        overlap = conn.execute(
            "SELECT id FROM emission_factors WHERE country_code = ?"
            " AND source = ? AND status = 'active' AND starts_on <= ?"
            " AND (ends_on IS NULL OR ends_on >= ?)",
            (country, source, (ends_on or date(9999, 12, 31)).isoformat(),
             starts_on.isoformat())).fetchone()
        if overlap is not None:
            raise StateError(f"factor {overlap['id']} already covers "
                             f"{country}/{source} in this window",
                             code="factor_overlap")
        return insert(conn, "emission_factor", actor,
                      country_code=country, source=source, status="active",
                      grams_co2e_per_kwh=grams_co2e_per_kwh,
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat() if ends_on else None,
                      reference=reference)


def end_factor(conn: sqlite3.Connection, factor_id: int, *, actor: str,
               ends_on: date) -> Record:
    """End a factor window when a successor factor takes over."""
    with transaction(conn):
        factor = load(conn, "emission_factor", factor_id)
        require_status(factor, "emission_factor", ("active",), "end")
        if ends_on.isoformat() < as_str(factor, "starts_on"):
            raise ValidationError("a factor cannot end before it starts",
                                  code="factor_ends_before_start")
        return apply(conn, "emission_factor", factor_id, actor,
                     status="ended", ends_on=ends_on.isoformat())


def factor_for(conn: sqlite3.Connection, *, country_code: str,
               source: str, on: date) -> Record:
    """The factor in force for a country and source on a date."""
    country = _country(country_code)
    if source not in FACTOR_SOURCES:
        raise ValidationError(f"unknown factor source {source!r}",
                              code="bad_factor_source")
    row = conn.execute(
        "SELECT id, grams_co2e_per_kwh, starts_on, ends_on, reference"
        " FROM emission_factors WHERE country_code = ? AND source = ?"
        " AND starts_on <= ? AND (ends_on IS NULL OR ends_on >= ?)"
        " ORDER BY starts_on DESC LIMIT 1",
        (country, source, on.isoformat(), on.isoformat())).fetchone()
    if row is None:
        raise StateError(f"no {source} factor for {country} on {on}",
                         code="factor_not_in_force")
    return {"country_code": country, "source": source,
            "on": on.isoformat(), "factor_id": int(row["id"]),
            "grams_co2e_per_kwh": int(row["grams_co2e_per_kwh"]),
            "starts_on": str(row["starts_on"]), "ends_on": row["ends_on"],
            "reference": row["reference"]}


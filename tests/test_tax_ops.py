"""Tax: dated rates by supply date, filings from charged tax."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, completed_session
from voltline.domain import tax_ops
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, rid, update_record


def _jurisdiction(conn: sqlite3.Connection, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "code": "EG-VAT", "name": "Egypt VAT",
        "country_code": "EG", "filing_frequency": "monthly"}
    values.update(kw)
    return tax_ops.register_jurisdiction(conn, **values)  # type: ignore[arg-type]


def _rate(conn: sqlite3.Connection, jurisdiction: Record, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "category": "standard", "rate_bps": 1400,
        "starts_on": date(2026, 1, 1)}
    values.update(kw)
    return tax_ops.add_rate(conn, rid(jurisdiction), **values)  # type: ignore[arg-type]


def _taxed_network(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    update_record(conn, get_entity("site"), rid(network["site"]),
                  {"country_code": "EG"}, actor=ACTOR)
    update_record(conn, get_entity("tariff"), rid(network["tariff"]),
                  {"tax_bps": 1400}, actor=ACTOR)


def test_register_validation(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as country:
        _jurisdiction(conn, country_code="EGY")
    assert country.value.code == "bad_country_code"
    with pytest.raises(ValidationError) as frequency:
        _jurisdiction(conn, filing_frequency="weekly")
    assert frequency.value.code == "bad_filing_frequency"
    registered = _jurisdiction(conn, registration_number="EG-123")
    assert registered["code"] == "EG-VAT"
    assert registered["filing_due_days"] == 30
    with pytest.raises(StateError) as duplicate:
        _jurisdiction(conn, code="eg-vat")
    assert duplicate.value.code == "jurisdiction_code_taken"


def test_jurisdiction_status(conn: sqlite3.Connection) -> None:
    jurisdiction = _jurisdiction(conn)
    off = tax_ops.set_jurisdiction_status(
        conn, rid(jurisdiction), actor=ACTOR, active=False)
    assert off["status"] == "inactive"
    with pytest.raises(StateError, match="already inactive"):
        tax_ops.set_jurisdiction_status(
            conn, rid(jurisdiction), actor=ACTOR, active=False)
    with pytest.raises(StateError, match="prepare filings"):
        tax_ops.prepare_filing(
            conn, rid(jurisdiction), actor=ACTOR,
            period_start=date(2026, 12, 1), period_end=date(2026, 12, 31))


def test_rate_windows(conn: sqlite3.Connection) -> None:
    jurisdiction = _jurisdiction(conn)
    _rate(conn, jurisdiction)
    with pytest.raises(StateError) as overlap:
        _rate(conn, jurisdiction, rate_bps=1500,
              starts_on=date(2026, 6, 1))
    assert overlap.value.code == "rate_overlap"
    with pytest.raises(ValidationError) as mismatch:
        _rate(conn, jurisdiction, category="zero", rate_bps=500)
    assert mismatch.value.code == "category_rate_mismatch"
    _rate(conn, jurisdiction, category="reduced", rate_bps=500,
          starts_on=date(2026, 1, 1), ends_on=date(2026, 12, 31))
    successor = _rate(conn, jurisdiction, category="reduced",
                      rate_bps=600, starts_on=date(2027, 1, 1))
    assert successor["rate_bps"] == 600


def test_rate_by_supply_date(conn: sqlite3.Connection) -> None:
    jurisdiction = _jurisdiction(conn)
    first = _rate(conn, jurisdiction, ends_on=date(2026, 12, 31))
    _rate(conn, jurisdiction, rate_bps=1500, starts_on=date(2027, 1, 1))
    december = tax_ops.rate_for(
        conn, rid(jurisdiction), category="standard",
        on=date(2026, 12, 15))
    assert december["rate_bps"] == 1400
    january = tax_ops.rate_for(
        conn, rid(jurisdiction), category="standard",
        on=date(2027, 1, 15))
    assert january["rate_bps"] == 1500
    ended = tax_ops.end_rate(
        conn, rid(first), actor=ACTOR, ends_on=date(2026, 12, 31))
    assert ended["status"] == "ended"
    with pytest.raises(StateError) as missing:
        tax_ops.rate_for(conn, rid(jurisdiction), category="exempt",
                         on=date(2026, 12, 15))
    assert missing.value.code == "rate_not_in_force"


def test_compute_tax(conn: sqlite3.Connection) -> None:
    jurisdiction = _jurisdiction(conn)
    _rate(conn, jurisdiction)
    computed = tax_ops.compute_tax(
        conn, rid(jurisdiction), category="standard",
        on=date(2026, 12, 10), taxable_cents=10_000)
    assert computed["tax_cents"] == 1400
    assert computed["gross_cents"] == 11_400
    with pytest.raises(ValidationError) as negative:
        tax_ops.compute_tax(conn, rid(jurisdiction), category="standard",
                            on=date(2026, 12, 10), taxable_cents=-1)
    assert negative.value.code == "bad_taxable_amount"


def test_prepare_filing(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    jurisdiction = _jurisdiction(conn)
    _taxed_network(conn, network)
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=11)
    filing = tax_ops.prepare_filing(
        conn, rid(jurisdiction), actor=ACTOR,
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31))
    # Each session: 950 taxable, 14% tax is 133, gross 1083.
    assert filing["session_count"] == 2
    assert filing["taxable_cents"] == 1900
    assert filing["tax_cents"] == 266
    assert filing["due_on"] == "2027-01-30"
    with pytest.raises(StateError) as overlap:
        tax_ops.prepare_filing(
            conn, rid(jurisdiction), actor=ACTOR,
            period_start=date(2026, 12, 15), period_end=date(2027, 1, 14))
    assert overlap.value.code == "filing_overlap"


def _draft(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    jurisdiction = _jurisdiction(conn)
    _taxed_network(conn, network)
    completed_session(conn, network, day=10)
    return tax_ops.prepare_filing(
        conn, rid(jurisdiction), actor=ACTOR,
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31))


"""Tax: dated rates by supply date, filings from charged tax."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, completed_session
from voltline.domain import tax_ops
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, rid, update_record


def _jurisdiction(conn: sqlite3.Connection, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR,
        "code": "EG-VAT",
        "name": "Egypt VAT",
        "country_code": "EG",
        "filing_frequency": "monthly",
        **kw,
    }
    return tax_ops.register_jurisdiction(conn, **values)  # type: ignore[arg-type]


def _rate(conn: sqlite3.Connection, jurisdiction: Record, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR,
        "category": "standard",
        "rate_bps": 1400,
        "starts_on": date(2026, 1, 1),
        **kw,
    }
    return tax_ops.add_rate(conn, rid(jurisdiction), **values)  # type: ignore[arg-type]


def _taxed_network(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    update_record(
        conn, get_entity("site"), rid(network["site"]), {"country_code": "EG"}, actor=ACTOR
    )
    update_record(
        conn, get_entity("tariff"), rid(network["tariff"]), {"tax_bps": 1400}, actor=ACTOR
    )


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
    off = tax_ops.set_jurisdiction_status(conn, rid(jurisdiction), actor=ACTOR, active=False)
    assert off["status"] == "inactive"
    with pytest.raises(StateError, match="already inactive"):
        tax_ops.set_jurisdiction_status(conn, rid(jurisdiction), actor=ACTOR, active=False)
    with pytest.raises(StateError, match="prepare filings"):
        tax_ops.prepare_filing(
            conn,
            rid(jurisdiction),
            actor=ACTOR,
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
        )


def test_rate_windows(conn: sqlite3.Connection) -> None:
    jurisdiction = _jurisdiction(conn)
    _rate(conn, jurisdiction)
    with pytest.raises(StateError) as overlap:
        _rate(conn, jurisdiction, rate_bps=1500, starts_on=date(2026, 6, 1))
    assert overlap.value.code == "rate_overlap"
    with pytest.raises(ValidationError) as mismatch:
        _rate(conn, jurisdiction, category="zero", rate_bps=500)
    assert mismatch.value.code == "category_rate_mismatch"
    _rate(
        conn,
        jurisdiction,
        category="reduced",
        rate_bps=500,
        starts_on=date(2026, 1, 1),
        ends_on=date(2026, 12, 31),
    )
    successor = _rate(
        conn, jurisdiction, category="reduced", rate_bps=600, starts_on=date(2027, 1, 1)
    )
    assert successor["rate_bps"] == 600


def test_rate_by_supply_date(conn: sqlite3.Connection) -> None:
    jurisdiction = _jurisdiction(conn)
    first = _rate(conn, jurisdiction, ends_on=date(2026, 12, 31))
    _rate(conn, jurisdiction, rate_bps=1500, starts_on=date(2027, 1, 1))
    december = tax_ops.rate_for(conn, rid(jurisdiction), category="standard", on=date(2026, 12, 15))
    assert december["rate_bps"] == 1400
    january = tax_ops.rate_for(conn, rid(jurisdiction), category="standard", on=date(2027, 1, 15))
    assert january["rate_bps"] == 1500
    ended = tax_ops.end_rate(conn, rid(first), actor=ACTOR, ends_on=date(2026, 12, 31))
    assert ended["status"] == "ended"
    with pytest.raises(StateError) as missing:
        tax_ops.rate_for(conn, rid(jurisdiction), category="exempt", on=date(2026, 12, 15))
    assert missing.value.code == "rate_not_in_force"


def test_compute_tax(conn: sqlite3.Connection) -> None:
    jurisdiction = _jurisdiction(conn)
    _rate(conn, jurisdiction)
    computed = tax_ops.compute_tax(
        conn, rid(jurisdiction), category="standard", on=date(2026, 12, 10), taxable_cents=10_000
    )
    assert computed["tax_cents"] == 1400
    assert computed["gross_cents"] == 11_400
    with pytest.raises(ValidationError) as negative:
        tax_ops.compute_tax(
            conn, rid(jurisdiction), category="standard", on=date(2026, 12, 10), taxable_cents=-1
        )
    assert negative.value.code == "bad_taxable_amount"


def test_prepare_filing(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    jurisdiction = _jurisdiction(conn)
    _taxed_network(conn, network)
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=11)
    filing = tax_ops.prepare_filing(
        conn,
        rid(jurisdiction),
        actor=ACTOR,
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
    )
    # Each session: 950 taxable, 14% tax is 133, gross 1083.
    assert filing["session_count"] == 2
    assert filing["taxable_cents"] == 1900
    assert filing["tax_cents"] == 266
    assert filing["due_on"] == "2027-01-30"
    with pytest.raises(StateError) as overlap:
        tax_ops.prepare_filing(
            conn,
            rid(jurisdiction),
            actor=ACTOR,
            period_start=date(2026, 12, 15),
            period_end=date(2027, 1, 14),
        )
    assert overlap.value.code == "filing_overlap"


def _draft(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    jurisdiction = _jurisdiction(conn)
    _taxed_network(conn, network)
    completed_session(conn, network, day=10)
    return tax_ops.prepare_filing(
        conn,
        rid(jurisdiction),
        actor=ACTOR,
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
    )


def test_file_pay_amend(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    filing = _draft(conn, network)
    with pytest.raises(ValidationError) as early:
        tax_ops.file_filing(
            conn,
            rid(filing),
            actor=ACTOR,
            filing_reference="EG-2026-12",
            filed_on=date(2026, 12, 15),
        )
    assert early.value.code == "filed_before_period_end"
    filed = tax_ops.file_filing(
        conn, rid(filing), actor=ACTOR, filing_reference="EG-2026-12", filed_on=date(2027, 1, 20)
    )
    assert filed["status"] == "filed"
    with pytest.raises(StateError) as amount:
        tax_ops.pay_filing(
            conn, rid(filing), actor=ACTOR, amount_cents=100, paid_on=date(2027, 1, 25)
        )
    assert amount.value.code == "filing_amount_mismatch"
    paid = tax_ops.pay_filing(
        conn, rid(filing), actor=ACTOR, amount_cents=133, paid_on=date(2027, 1, 25)
    )
    assert paid["status"] == "paid"
    amended = tax_ops.amend_filing(conn, rid(filing), actor=ACTOR, reason="missed roaming sessions")
    assert amended["status"] == "amended"
    refiled = tax_ops.file_filing(
        conn, rid(filing), actor=ACTOR, filing_reference="EG-2026-12-A", filed_on=date(2027, 2, 1)
    )
    assert refiled["filing_reference"] == "EG-2026-12-A"


def test_summary_due_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    jurisdiction = _jurisdiction(conn)
    _rate(conn, jurisdiction)
    _taxed_network(conn, network)
    completed_session(conn, network, day=10)
    filing = tax_ops.prepare_filing(
        conn,
        rid(jurisdiction),
        actor=ACTOR,
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
    )
    tax_ops.file_filing(
        conn, rid(filing), actor=ACTOR, filing_reference="EG-2026-12", filed_on=date(2027, 1, 20)
    )
    summary = tax_ops.jurisdiction_summary(conn, rid(jurisdiction), date(2027, 1, 25))
    assert summary["current_rates_bps"] == {"standard": 1400}
    assert summary["tax_outstanding_cents"] == 133
    due = tax_ops.filings_due(conn, date(2027, 1, 25), within_days=10)
    assert due["due_count"] == 1 and due["tax_cents"] == 133
    report = tax_ops.tax_report(conn, *DECEMBER)
    assert report["filings"] == 1
    assert report["effective_rate_permille"] == 140


def test_tax_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    registered = cli_json(
        db_path,
        "tax-jurisdiction",
        "register",
        "--code",
        "EG-VAT",
        "--name",
        "Egypt VAT",
        "--country-code",
        "EG",
        "--filing-frequency",
        "monthly",
    )
    jurisdiction_id = str(registered["id"])
    cli_json(
        db_path,
        "tax-jurisdiction",
        "add-rate",
        jurisdiction_id,
        "--category",
        "standard",
        "--rate-bps",
        "1400",
        "--starts-on",
        "2026-01-01",
    )
    computed = cli_json(
        db_path,
        "tax-jurisdiction",
        "compute",
        jurisdiction_id,
        "--category",
        "standard",
        "--on",
        "2026-12-10",
        "--taxable-cents",
        "10000",
    )
    assert computed["tax_cents"] == 1400
    filing = cli_json(
        db_path,
        "tax-jurisdiction",
        "prepare-filing",
        jurisdiction_id,
        "--period-start",
        "2026-12-01",
        "--period-end",
        "2026-12-31",
    )
    assert filing["status"] == "draft"
    summary = cli_json(
        db_path, "tax-jurisdiction", "summary", jurisdiction_id, "--today", "2027-01-15"
    )
    assert summary["filings"] == 1

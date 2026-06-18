"""Brand: renewals extend from expiry, domains unique."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, refusal_code
from voltline.domain import brand_ops
from voltline.errors import StateError
from voltline.store import rid


def test_renewals_extend_from_expiry(conn: sqlite3.Connection) -> None:
    mark = brand_ops.file_trademark(
        conn, actor=ACTOR, mark="VOLTLINE", jurisdiction="EG",
        classes="9,37", filed_on=date(2026, 1, 1),
        expires_on=date(2036, 1, 1))
    brand_ops.register_mark(conn, rid(mark), actor=ACTOR)
    renewed = brand_ops.renew_mark(
        conn, rid(mark), actor=ACTOR, years=10)
    assert str(renewed["expires_on"]) > "2045-12-01"
    domain = brand_ops.register_domain(
        conn, actor=ACTOR, domain="Voltline.example",
        registrar="RegCo", registered_on=date(2026, 1, 1),
        expires_on=date(2027, 1, 1), renewal_cents=1500)
    with pytest.raises(StateError) as duplicate:
        brand_ops.register_domain(
            conn, actor=ACTOR, domain="voltline.example",
            registrar="RegCo", registered_on=date(2026, 1, 1), expires_on=date(2027, 1, 1))
    assert duplicate.value.code == "domain_held"
    due = brand_ops.renewals_due(conn, date(2026, 12, 1),
                                 within_days=90)
    assert due["domain_count"] == 1
    assert domain["domain"] == "voltline.example"
    assert refusal_code(lambda: brand_ops.renew_mark(
        conn, rid(mark), actor=ACTOR, years=0)) == "bad_renewal_years"
    assert refusal_code(lambda: brand_ops.register_domain(
        conn, actor=ACTOR, domain="nodot", registrar="RegCo",
        registered_on=date(2026, 1, 1),
        expires_on=date(2027, 1, 1))) == "bad_domain"
    report = brand_ops.brand_report(conn, date(2027, 1, 1), date(2027, 1, 31))
    assert (report["domain_count"], report["renewal_cents"]) == (1, 1500)


def test_brand_cli(db_path: Path) -> None:
    mark = cli_json(
        db_path, "trademark", "file", "--mark", "VOLTLINE",
        "--jurisdiction", "EG", "--classes", "9,37",
        "--filed-on", "2026-01-01", "--expires-on", "2036-01-01")
    assert mark["status"] == "pending"

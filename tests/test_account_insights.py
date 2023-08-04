"""Account insights: credit risk, API keys, cohorts, compatibility."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, make
from voltline.domain import account_insights, accounts, campaigns, customer_insights, invoicing
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_credit_risk_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    network_session = completed_session(conn, network, day=10)
    assert network_session["amount_cents"] == 950
    tight = make(conn, "customer", credit_limit_cents=1_000)
    completed_session(conn, network, day=11, customer=tight)
    tight_invoice = invoicing.generate_invoice(
        conn, actor=ACTOR, customer_id=rid(tight), due_days=0,
        period_start=DEC[0], period_end=DEC[1])
    invoicing.issue_invoice(conn, rid(tight_invoice), actor=ACTOR)
    invoicing.sweep_overdue_invoices(conn, actor=ACTOR, today=date(2027, 1, 20))
    over = make(conn, "customer", credit_limit_cents=500)
    completed_session(conn, network, day=12, customer=over)
    make(conn, "customer", status="closed")
    report = account_insights.credit_risk_report(conn, limit=2)
    assert report["customers_considered"] == 3
    assert report["excluded_closed"] == 1
    assert report["tier_counts"] == {
        "over_limit": 1, "high": 1, "medium": 0, "low": 1}
    assert report["truncated"] is True
    assert [row["customer_id"] for row in report["customers"]] == [
        rid(over), rid(tight)]
    assert report["customers"][0]["utilisation_permille"] == 1900
    assert report["customers"][0]["credit_headroom_cents"] == -450
    assert report["customers"][1]["overdue_cents"] == 950
    assert report["customers"][1]["risk_tier"] == "high"
    assert report["total_overdue_cents"] == 950
    with pytest.raises(ValidationError):
        account_insights.credit_risk_report(conn, limit=0)

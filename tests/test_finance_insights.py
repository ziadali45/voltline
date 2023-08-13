"""Finance insights over seeded sessions, invoices and settlements."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, generated_invoice, make
from voltline.domain import billing_insights, charging, finance_insights, invoicing, roaming
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _pay(conn: sqlite3.Connection, customer: Record, amount: int, method: str,
         day: int, reference: str) -> Record:
    return invoicing.record_payment(
        conn, actor=ACTOR, customer_id=rid(customer), amount_cents=amount,
        method=method, reference=reference,
        received_at=datetime(2026, 12, day, 9, 0, tzinfo=UTC))


def _tariff_session(conn: sqlite3.Connection, network: dict[str, Record],
                    customer: Record, tariff: Record, day: int) -> Record:
    started = charging.start_session(
        conn, actor=ACTOR, tariff_id=rid(tariff),
        connector_id=rid(network["connector"]), customer_id=rid(customer),
        start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, day, 10, 0, tzinfo=UTC))
    return charging.stop_session(
        conn, rid(started), actor=ACTOR, end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, day, 11, 0, tzinfo=UTC))


def test_revenue_recognition(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    direct = completed_session(conn, network, day=10)
    assert direct["amount_cents"] == 950
    generated_invoice(conn, network)
    revenue_partner = make(conn, "roaming_partner")
    completed_session(conn, network, day=11, partner=revenue_partner,
                      external_id="EXT-REV-1")
    euro_tariff = make(conn, "tariff", currency="EUR", tax_bps=1000)
    euro_customer = make(conn, "customer")
    euro_session = _tariff_session(conn, network, euro_customer, euro_tariff, 12)
    assert euro_session["amount_cents"] == 1045
    assert euro_session["tax_cents"] == 95
    _pay(conn, network["customer"], 500, "card", 15, "REV-PAY-1")
    refunded = _pay(conn, network["customer"], 200, "wallet", 16, "REV-PAY-2")
    invoicing.refund_payment(conn, rid(refunded), actor=ACTOR)
    report = finance_insights.revenue_recognition(conn, *DEC)
    by_currency = {row["currency"]: row for row in report["by_currency"]}
    assert by_currency["USD"]["sessions"] == 2
    assert by_currency["USD"]["gross_cents"] == 1900
    assert by_currency["USD"]["roaming_cents"] == 950
    assert by_currency["USD"]["uninvoiced_sessions"] == 1
    assert by_currency["EUR"]["gross_cents"] == 1045
    assert by_currency["EUR"]["tax_cents"] == 95
    assert by_currency["EUR"]["net_cents"] == 950
    assert report["sessions"] == 3
    assert report["gross_cents"] == 2945
    assert report["net_cents"] == 2850
    assert report["uninvoiced_cents"] == 1995
    assert report["cash_received_cents"] == 500
    assert report["refunded_receipts_cents"] == 200
    assert report["net_cash_cents"] == 300

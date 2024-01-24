"""Cross-customer reports: account attributes against money and activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import DEC, make
from voltline.domain import cross_customer
from voltline.store import Record, rid


def test_customer_status_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "payment", customer_id=rid(network["customer"]),
         amount_cents=1000, method="card", status="completed",
         received_at="2026-12-10T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         amount_cents=200, method="card", status="refunded",
         received_at="2026-12-11T12:00:00Z")
    suspended = make(conn, "customer", status="suspended")
    make(conn, "payment", customer_id=rid(suspended),
         amount_cents=500, method="wallet", status="failed",
         received_at="2026-12-12T12:00:00Z")
    report = cross_customer.customer_status_payments(conn, *DEC)
    by_customer_status = {row["customer_status"]: row for row in report["statuses"]}
    assert by_customer_status["active"]["customers"] == 1
    assert by_customer_status["active"]["payments"] == 2
    assert by_customer_status["active"]["completed_cents"] == 1000
    assert by_customer_status["active"]["net_cents"] == 800
    assert by_customer_status["suspended"]["failed"] == 1
    assert by_customer_status["suspended"]["failure_permille"] == 1000
    assert by_customer_status["closed"]["payments"] == 0
    assert report["payments"] == 3
    assert report["net_cents"] == 800

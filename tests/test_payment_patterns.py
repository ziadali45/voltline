"""Payment pattern reports against seeded payments."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, issued_invoice
from voltline.domain import invoicing, payment_patterns
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_payment_allocation_lag(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plag_invoice = issued_invoice(conn, network, day=10)
    plag_customer = rid(network["customer"])
    plag_cases = (
        (100, datetime(2026, 12, 20, 9, tzinfo=UTC)),
        (200, datetime(2027, 1, 10, 9, tzinfo=UTC)),
        (300, datetime(2027, 1, 20, 9, tzinfo=UTC)),
        (350, datetime(2027, 2, 10, 9, tzinfo=UTC)),
    )
    for plag_amount, plag_when in plag_cases:
        invoicing.record_payment(
            conn,
            actor=ACTOR,
            customer_id=plag_customer,
            amount_cents=plag_amount,
            method="card",
            invoice_id=rid(plag_invoice),
            received_at=plag_when,
        )
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        amount_cents=500,
        method="wallet",
        customer_id=plag_customer,
        received_at=datetime(2026, 12, 15, 10, tzinfo=UTC),
    )
    plag_report = payment_patterns.allocation_lag_bands(conn, date(2026, 12, 1), date(2027, 2, 28))
    plag_by_band = {row["band"]: row for row in plag_report["bands"]}
    assert plag_by_band["early"]["payments"] == 1
    assert plag_by_band["early"]["average_lag_milli_days"] == -25_000
    assert plag_by_band["on_time"]["amount_cents"] == 200
    assert plag_by_band["on_time"]["average_lag_milli_days"] == -4_000
    assert plag_by_band["late"]["average_lag_milli_days"] == 6_000
    assert plag_by_band["very_late"]["amount_cents"] == 350
    assert plag_by_band["very_late"]["share_permille"] == 250
    assert plag_report["allocated_payments"] == 4
    assert plag_report["allocated_cents"] == 950
    assert plag_report["unallocated_payments"] == 1
    assert plag_report["unallocated_cents"] == 500

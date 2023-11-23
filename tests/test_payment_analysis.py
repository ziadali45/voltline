"""Payment analysis reports."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC
from voltline.domain import invoicing, payment_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_payment_method_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    mix_customer = rid(network["customer"])
    invoicing.record_payment(conn, actor=ACTOR, customer_id=mix_customer,
                             amount_cents=1000, method="card",
                             received_at=datetime(2026, 12, 5, 9, tzinfo=UTC))
    invoicing.record_payment(conn, actor=ACTOR, method="wallet",
                             customer_id=mix_customer, amount_cents=300,
                             received_at=datetime(2026, 12, 6, 9, tzinfo=UTC))
    cash_payment = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=mix_customer, amount_cents=200, method="cash",
        received_at=datetime(2026, 12, 7, 9, tzinfo=UTC))
    invoicing.refund_payment(conn, rid(cash_payment), actor=ACTOR)
    mix_report = payment_analysis.method_mix(conn, *DEC)
    mix_by_method = {row["method"]: row for row in mix_report["methods"]}
    assert mix_by_method["card"]["completed_cents"] == 1000
    assert mix_by_method["card"]["share_permille"] == 769
    assert mix_by_method["cash"]["refunded_cents"] == 200
    assert mix_by_method["cash"]["net_cents"] == -200
    assert mix_by_method["bank_transfer"]["payments"] == 0
    assert mix_report["completed_cents"] == 1300
    assert mix_report["net_cents"] == 1100
    assert mix_report["methods_in_use"] == 3

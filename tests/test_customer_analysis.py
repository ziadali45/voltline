"""Customer analysis reports against seeded accounts."""

from __future__ import annotations

import sqlite3

from conftest import completed_session, make
from voltline.domain import customer_analysis
from voltline.store import Record, rid


def test_credit_headroom(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=23, end_meter=21_000_000)
    make(conn, "customer", credit_limit_cents=100, balance_cents=250)
    report = customer_analysis.credit_headroom(conn)
    tightest = report["customers"][0]
    assert tightest["over_limit"] is True
    assert tightest["headroom_cents"] == -150
    assert tightest["utilisation_permille"] == 2500
    assert report["over_limit_customers"] == 1
    seeded_row = report["customers"][1]
    assert seeded_row["customer_id"] == rid(network["customer"])
    assert seeded_row["balance_cents"] == 950
    assert seeded_row["headroom_cents"] == 99_050

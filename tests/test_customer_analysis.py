"""Customer analysis reports against seeded accounts."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session, make
from voltline.domain import customer_analysis
from voltline.store import Record, rid


def test_credit_headroom(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tight_customer = make(conn, "customer", credit_limit_cents=100)
    completed_session(conn, network, day=23, customer=tight_customer)
    report = customer_analysis.credit_headroom(conn)
    tightest = report["customers"][0]
    assert tightest["over_limit"] is True
    assert tightest["headroom_cents"] == -850
    assert tightest["utilisation_permille"] == 9500
    assert report["over_limit_customers"] == 1
    seeded_row = report["customers"][1]
    assert seeded_row["customer_id"] == rid(network["customer"])
    assert seeded_row["balance_cents"] == 0
    assert seeded_row["headroom_cents"] == 100_000


def test_spend_tiers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=18, end_meter=21_000_000)
    make(conn, "customer", name="Dormant One")
    make(conn, "customer", name="Dormant Two")
    report = customer_analysis.spend_tiers(conn, *DEC)
    by_tier = {row["tier"]: row for row in report["tiers"]}
    assert by_tier["under_50"]["customers"] == 1
    assert by_tier["under_50"]["spend_cents"] == 950
    assert by_tier["no_spend"]["customers"] == 2
    assert report["customers"] == 3 and report["active_customers"] == 1
    assert by_tier["no_spend"]["customer_share_permille"] == 667


def test_session_cadence(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=19, end_meter=21_000_000)
    completed_session(conn, network, day=19, end_meter=11_000_000)
    completed_session(conn, network, day=21, end_meter=21_000_000)
    report = customer_analysis.session_cadence(conn, *DEC)
    cadence_lead = report["customers"][0]
    assert (cadence_lead["sessions"], cadence_lead["active_days"]) == (3, 2)
    assert cadence_lead["sessions_per_active_day_milli"] == 1500
    assert cadence_lead["first_session_at"] == "2026-12-19T10:00:00Z"
    assert cadence_lead["last_session_at"] == "2026-12-21T10:00:00Z"
    assert report["sessions"] == 3 and report["spend_cents"] == 2400

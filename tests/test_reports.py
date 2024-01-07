"""Revenue, utilisation and session statistics reports."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, reports
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_revenue_by_site_includes_idle_sites(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network)
    make(conn, "site", name="Quiet", code="QUIET")
    rows = reports.revenue_by_site(conn, *DEC)
    assert rows[0]["site_code"] == network["site"]["code"]
    assert rows[0]["sessions"] == 1
    assert rows[0]["revenue_cents"] == 950
    assert rows[0]["energy_mwh"] == 20_000_000
    quiet = next(row for row in rows if row["site_code"] == "QUIET")
    assert quiet["sessions"] == 0
    assert quiet["revenue_cents"] == 0


def test_revenue_by_tariff_and_day(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=10, end_meter=11_000_000)
    completed_session(conn, network, day=12, end_meter=6_000_000)
    by_tariff = reports.revenue_by_tariff(conn, *DEC)
    assert by_tariff[0]["sessions"] == 3
    assert by_tariff[0]["revenue_cents"] == 950 + 500 + 275
    by_day = reports.revenue_by_day(conn, *DEC)
    assert [(row["day"], row["sessions"]) for row in by_day] == [
        ("2026-12-10", 2), ("2026-12-12", 1),
    ]
    assert by_day[0]["revenue_cents"] == 1450


def test_revenue_period_excludes_outside(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    november = reports.revenue_by_day(conn, date(2026, 11, 1), date(2026, 11, 30))
    assert november == []


def test_connector_status_counts(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "connector", charge_point_id=network["charge_point"]["id"],
         label="B", standard="type2", status="faulted")
    rows = reports.connector_status_counts(conn)
    by_key = {(row["status"], row["standard"]): row["connectors"] for row in rows}
    assert by_key[("available", "ccs")] == 1
    assert by_key[("faulted", "type2")] == 1


def test_site_utilisation_permille(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)  # 60 busy minutes, 1 connector
    rows = reports.site_utilisation(conn, date(2026, 12, 10), date(2026, 12, 10))
    row = rows[0]
    assert row["connectors"] == 1
    assert row["busy_minutes"] == 60
    # 60 / 1440 = 41.66 permille -> 41
    assert row["utilisation_permille"] == 41


def test_session_statistics_exact_averages(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=11, end_meter=11_000_000)
    stats = reports.session_statistics(conn, *DEC)
    assert stats["sessions"] == 2
    assert stats["energy_mwh"] == 30_000_000
    assert stats["revenue_cents"] == 1450
    assert stats["avg_energy_mwh_milli"] == 15_000_000_000
    assert stats["avg_amount_cents_milli"] == 725_000
    assert stats["avg_duration_minutes_milli"] == 60_000
    assert stats["max_energy_mwh"] == 20_000_000


def test_session_statistics_empty_period(conn: sqlite3.Connection) -> None:
    stats = reports.session_statistics(conn, *DEC)
    assert stats["sessions"] == 0
    assert stats["avg_amount_cents_milli"] == 0
    assert stats["revenue_cents"] == 0


def test_report_durations_round_to_nearest_minute(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    # 91 seconds is 1.52 minutes: truncation would report 1 busy
    # minute, nearest-minute rounding (the house rule) reports 2.
    started = start_session(
        conn, network, started_at=datetime(2026, 12, 10, 10, 0, 0, tzinfo=UTC))
    charging.stop_session(
        conn, rid(started), actor=ACTOR, end_meter_mwh=2_000_000,
        ended_at=datetime(2026, 12, 10, 10, 1, 31, tzinfo=UTC))
    stats = reports.session_statistics(conn, *DEC)
    assert stats["avg_duration_minutes_milli"] == 2_000
    rows = reports.site_utilisation(conn, date(2026, 12, 10), date(2026, 12, 10))
    assert rows[0]["busy_minutes"] == 2

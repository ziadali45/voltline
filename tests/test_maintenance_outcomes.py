"""Maintenance outcome reports."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, seeded_job
from voltline.domain import faults, maintenance_outcomes
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_maintenance_scheduled_weekday(
        conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mday_point = rid(network["charge_point"])
    monday_job = seeded_job(conn, mday_point, "Monday fix", date(2026, 12, 7),
                            "Ada", 10_000)
    faults.start_maintenance(conn, rid(monday_job), actor=ACTOR)
    faults.complete_maintenance(conn, rid(monday_job), actor=ACTOR,
                                actual_cost_cents=9_000,
                                moment=datetime(2026, 12, 7, 15, tzinfo=UTC))
    seeded_job(conn, mday_point, "Monday check", date(2026, 12, 14), "Ben", 5_000)
    seeded_job(conn, mday_point, "Saturday fix", date(2026, 12, 12), "Ada", 7_000)
    mday_report = maintenance_outcomes.scheduled_weekday(conn, *DEC)
    mday_by_label = {row["weekday"]: row for row in mday_report["weekdays"]}
    assert mday_by_label["monday"]["jobs"] == 2
    assert mday_by_label["monday"]["completed"] == 1
    assert mday_by_label["monday"]["completion_permille"] == 500
    assert mday_by_label["monday"]["actual_cents"] == 9_000
    assert mday_by_label["saturday"]["open_jobs"] == 1
    assert mday_by_label["sunday"]["jobs"] == 0
    assert mday_report["busiest_weekday"] == "monday"
    assert mday_report["weekend_jobs"] == 1
    assert mday_report["estimated_cents"] == 22_000


def test_maintenance_estimate_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    acc_point = rid(network["charge_point"])
    acc_cases = (("Under job", date(2026, 12, 7), 10_000, 7_000),
                 ("Accurate job", date(2026, 12, 8), 10_000, 11_000),
                 ("Over job", date(2026, 12, 9), 5_000, 9_000),
                 ("Unquoted job", date(2026, 12, 10), 0, 3_000))
    for acc_title, acc_day, acc_estimate, acc_actual in acc_cases:
        acc_job = seeded_job(conn, acc_point, acc_title, acc_day, "Ada",
                             acc_estimate)
        faults.start_maintenance(conn, rid(acc_job), actor=ACTOR)
        faults.complete_maintenance(
            conn, rid(acc_job), actor=ACTOR, actual_cost_cents=acc_actual,
            moment=datetime(2026, 12, acc_day.day, 16, tzinfo=UTC))
    acc_report = maintenance_outcomes.estimate_accuracy(conn, *DEC)
    acc_by_band = {row["band"]: row for row in acc_report["bands"]}
    assert acc_by_band["under"]["jobs"] == 1
    assert acc_by_band["under"]["variance_cents"] == -3_000
    assert acc_by_band["under"]["average_variance_milli_cents"] == -3_000_000
    assert acc_by_band["accurate"]["variance_cents"] == 1_000
    assert acc_by_band["over"]["actual_cents"] == 9_000
    assert acc_by_band["no_estimate"]["share_permille"] == 250
    assert acc_report["jobs"] == 4
    assert acc_report["estimated_cents"] == 25_000
    assert acc_report["actual_cents"] == 30_000
    assert acc_report["variance_cents"] == 5_000

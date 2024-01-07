"""Maintenance analysis reports against seeded jobs."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, make, seeded_fault, seeded_job
from voltline.domain import faults, maintenance_analysis, maintenance_outcomes
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_maintenance_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mix_point = rid(network["charge_point"])
    seeded_job(conn, mix_point, "Mix overdue", date(2026, 12, 20), "Ada", 10_000)
    active_job = seeded_job(conn, mix_point, "Mix active", date(2026, 12, 30), "Ben", 20_000)
    done_job = seeded_job(conn, mix_point, "Mix done", date(2026, 12, 10), "Ada", 10_000)
    faults.complete_maintenance(conn, rid(done_job), actor=ACTOR, actual_cost_cents=12_000,
                                moment=datetime(2026, 12, 11, 10, 0, tzinfo=UTC))
    cancelled_job = seeded_job(conn, mix_point, "Mix cancelled", date(2027, 1, 5), None, 5_000)
    faults.cancel_maintenance(conn, rid(cancelled_job), actor=ACTOR)
    active_job_id = rid(active_job)
    faults.start_maintenance(conn, active_job_id, actor=ACTOR)
    mix_report = maintenance_analysis.job_status_mix(conn, date(2026, 12, 31))
    mix_by_status = {row["job_status"]: row for row in mix_report["statuses"]}
    assert mix_by_status["scheduled"]["overdue_jobs"] == 1
    assert mix_by_status["in_progress"]["overdue_jobs"] == 1
    assert mix_by_status["completed"]["actual_vs_estimate_permille"] == 1200
    assert mix_by_status["cancelled"]["estimated_cents"] == 5_000
    assert mix_report["jobs"] == 4 and mix_report["open_jobs"] == 2
    assert mix_report["overdue_jobs"] == 2
    assert mix_report["completion_permille"] == 500


def test_technician_outcomes(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tech_point = rid(network["charge_point"])
    ada_done = seeded_job(conn, tech_point, "Ada done", date(2026, 12, 10), "Ada", 10_000)
    faults.complete_maintenance(conn, rid(ada_done), actor=ACTOR, actual_cost_cents=12_000,
                                moment=datetime(2026, 12, 11, 9, 0, tzinfo=UTC))
    seeded_job(conn, tech_point, "Ada overdue", date(2026, 12, 20), "Ada", 5_000)
    ben_active = seeded_job(conn, tech_point, "Ben active", date(2027, 1, 3), "Ben", 20_000)
    faults.start_maintenance(conn, rid(ben_active), actor=ACTOR)
    ben_cancelled = seeded_job(conn, tech_point, "Ben cancelled", date(2027, 1, 4), "Ben", 3_000)
    faults.cancel_maintenance(conn, rid(ben_cancelled), actor=ACTOR)
    seeded_job(conn, tech_point, "Unassigned future", date(2027, 1, 10), None, 7_000)
    tech_report = maintenance_analysis.technician_outcomes(conn, date(2026, 12, 31))
    tech_lead = tech_report["technicians"][0]
    assert tech_lead["technician"] == "Ada" and tech_lead["overdue_jobs"] == 1
    assert tech_lead["completion_permille"] == 1000
    assert tech_lead["actual_vs_estimate_permille"] == 1200
    assert tech_lead["average_actual_milli_cents"] == 12_000_000
    assert tech_report["unassigned_jobs"] == 1
    assert tech_report["jobs"] == 5 and tech_report["open_jobs"] == 3


def test_site_maintenance_burden(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    burden_point = rid(network["charge_point"])
    seeded_job(conn, burden_point, "Burden overdue", date(2026, 12, 20), "Ada", 10_000)
    burden_done = seeded_job(conn, burden_point, "Burden done", date(2026, 12, 10), "Ada", 8_000)
    faults.complete_maintenance(conn, rid(burden_done), actor=ACTOR, actual_cost_cents=9_000,
                                moment=datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    other_site = make(conn, "site", name="Burden Other", code="BURDEN-OTHER",
                      status="active", grid_capacity_kw=200)
    other_point = make(conn, "charge_point", site_id=rid(other_site), serial="BURDEN-CP-2")
    seeded_job(conn, rid(other_point), "Burden future", date(2027, 1, 10), "Ben", 4_000)
    make(conn, "site", name="Burden Quiet", code="BURDEN-QUIET", status="planned",
         grid_capacity_kw=100, country_code="EG")
    burden_report = maintenance_analysis.site_burden(conn, date(2026, 12, 31))
    burden_lead = burden_report["sites"][0]
    assert burden_lead["site_code"] == network["site"]["code"]
    assert burden_lead["jobs"] == 2 and burden_lead["overdue_jobs"] == 1
    assert burden_lead["jobs_per_point_milli"] == 2000
    assert burden_lead["open_estimated_cents"] == 10_000
    assert burden_lead["completion_permille"] == 1000
    assert burden_report["quiet_sites"] == 1
    assert burden_report["jobs"] == 3


def test_maintenance_fault_linkage(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    link_point = rid(network["charge_point"])
    critical_fault = seeded_fault(conn, link_point, "LINK-CRIT", "critical",
                                  datetime(2026, 12, 5, 8, 0, tzinfo=UTC))
    critical_job = faults.schedule_maintenance(
        conn, actor=ACTOR, charge_point_id=link_point, title="Critical repair",
        scheduled_for=date(2026, 12, 6), fault_id=rid(critical_fault),
        technician="Ada", estimated_cost_cents=10_000)
    faults.complete_maintenance(conn, rid(critical_job), actor=ACTOR,
                                actual_cost_cents=15_000,
                                moment=datetime(2026, 12, 7, 9, 0, tzinfo=UTC))
    high_fault = seeded_fault(conn, link_point, "LINK-HIGH", "high",
                              datetime(2026, 12, 7, 8, 0, tzinfo=UTC))
    faults.schedule_maintenance(
        conn, actor=ACTOR, charge_point_id=link_point, title="High repair",
        scheduled_for=date(2026, 12, 8), fault_id=rid(high_fault),
        technician="Ben", estimated_cost_cents=6_000)
    unlinked_job = seeded_job(conn, link_point, "Preventive check",
                              date(2026, 12, 9), "Ada", 2_000)
    faults.cancel_maintenance(conn, rid(unlinked_job), actor=ACTOR)
    link_report = maintenance_outcomes.fault_linkage(
        conn, date(2026, 12, 1), date(2026, 12, 31))
    link_lead = link_report["severities"][0]
    assert link_lead["severity"] == "critical" and link_lead["jobs"] == 1
    assert link_lead["actual_vs_estimate_permille"] == 1500
    assert link_lead["share_permille"] == 333
    assert link_report["fault_linked_jobs"] == 2
    assert link_report["unlinked_jobs"] == 1
    assert link_report["faults"] == 2


def test_maintenance_cost_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cost_point = rid(network["charge_point"])
    band_specs = (("Band zero", 5_000, 0, 10), ("Band small", 10_000, 7_500, 11),
                  ("Band mid", 20_000, 25_000, 12), ("Band large", 50_000, 60_000, 13))
    for band_title, band_estimate, band_actual, band_day in band_specs:
        band_job = seeded_job(conn, cost_point, band_title,
                              date(2026, 12, band_day), "Ada", band_estimate)
        faults.complete_maintenance(
            conn, rid(band_job), actor=ACTOR, actual_cost_cents=band_actual,
            moment=datetime(2026, 12, band_day, 12, 0, tzinfo=UTC))
    cost_report = maintenance_outcomes.cost_bands(conn, date(2026, 12, 1), date(2026, 12, 31))
    cost_by_band = {row["cost_band"]: row for row in cost_report["bands"]}
    assert cost_by_band["zero"]["jobs"] == 1
    assert cost_by_band["under_100"]["variance_cents"] == -2_500
    assert cost_by_band["100_to_499"]["over_estimate_permille"] == 1000
    assert cost_by_band["500_plus"]["average_actual_milli_cents"] == 60_000_000
    assert cost_report["jobs"] == 4
    assert cost_report["estimated_cents"] == 85_000
    assert cost_report["actual_cents"] == 92_500
    assert cost_report["over_estimate_jobs"] == 2

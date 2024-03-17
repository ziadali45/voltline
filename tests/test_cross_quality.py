"""Cross-quality reports: service outcomes joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, make, make_campaign, seeded_fault
from voltline.domain import cross_quality, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_fault_severity_source_matrix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-SV1",
            severity="high", status="open", source="telemetry",
            reported_at="2026-12-10T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-SV2",
            severity="low", status="open", source="customer",
            reported_at="2026-12-11T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-SV3",
            severity="medium", status="open", source="operator",
            reported_at="2026-12-12T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-SV4",
            severity="critical", status="open", source="inspection",
            reported_at="2026-12-13T09:00:00Z")
    report = cross_quality.fault_severity_source_matrix(conn, *DEC)
    by_sevsrc = {row["severity"]: row for row in report["severities"]}
    assert by_sevsrc['high']["faults"] == 1
    assert by_sevsrc['high']["telemetry"] == 1
    assert by_sevsrc['high']["telemetry_permille"] == 1000
    assert by_sevsrc['low']["faults"] == 1
    assert by_sevsrc['low']["customer"] == 1
    assert by_sevsrc['medium']["operator"] == 1
    assert by_sevsrc['critical']["inspection"] == 1
    assert by_sevsrc['critical']["open_faults"] == 1
    assert report["faults"] == 4
    assert report["telemetry"] == 1


def test_maintenance_estimate_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    estband_fault = seeded_fault(conn, rid(network["charge_point"]), "E-EST", "high",
            datetime(2026, 12, 10, 9, tzinfo=UTC))
    estband_done = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace fan",
            scheduled_for=date(2026, 12, 11), fault_id=rid(estband_fault), technician="Ada",
            estimated_cost_cents=8_000)
    faults.complete_maintenance(conn, rid(estband_done), actor=ACTOR, actual_cost_cents=9_000,
            moment=datetime(2026, 12, 11, 14, tzinfo=UTC))
    faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Inspect cable",
            scheduled_for=date(2026, 12, 12), technician="Ben")
    estband_big = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Rebuild cabinet",
            scheduled_for=date(2026, 12, 13), technician="Ada", estimated_cost_cents=25_000)
    faults.cancel_maintenance(conn, rid(estband_big), actor=ACTOR)
    report = cross_quality.maintenance_estimate_band_outcomes(conn, *DEC)
    by_estband = {row["estimate_band"]: row for row in report["bands"]}
    assert by_estband['50_to_199']["jobs"] == 1
    assert by_estband['50_to_199']["completed"] == 1
    assert by_estband['50_to_199']["actual_cents"] == 9000
    assert by_estband['50_to_199']["actual_vs_estimate_permille"] == 1125
    assert by_estband['50_to_199']["severe_linked"] == 1
    assert by_estband['no_estimate']["jobs"] == 1
    assert by_estband['no_estimate']["scheduled"] == 1
    assert by_estband['200_plus']["jobs"] == 1
    assert by_estband['200_plus']["cancelled"] == 1
    assert by_estband['under_50']["jobs"] == 0
    assert report["jobs"] == 3


def test_campaign_status_version_targets(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campver_draft = make_campaign(conn, "Winter rollout")
    make(conn, "campaign_target", campaign_id=rid(campver_draft),
            charge_point_id=rid(network["charge_point"]), status="updated")
    campver_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    make(conn, "campaign_target", campaign_id=rid(campver_draft),
            charge_point_id=rid(campver_point), status="failed")
    campver_rolling = make(conn, "firmware_campaign", name="Spring rollout",
            target_version="2.1.0", status="rolling", scheduled_for="2026-12-20")
    make(conn, "campaign_target", campaign_id=rid(campver_rolling),
            charge_point_id=rid(network["charge_point"]), status="pending")
    report = cross_quality.campaign_status_version_targets(conn, *DEC)
    by_campver = {row["campaign_status"]: row for row in report["statuses"]}
    assert by_campver['draft']["campaigns"] == 1
    assert by_campver['draft']["targets"] == 2
    assert by_campver['draft']["updated"] == 1
    assert by_campver['draft']["failed"] == 1
    assert by_campver['draft']["versions"] == 1
    assert by_campver['rolling']["campaigns"] == 1
    assert by_campver['rolling']["targets"] == 1
    assert by_campver['rolling']["pending"] == 1
    assert by_campver['completed']["campaigns"] == 0
    assert report["campaigns"] == 2
    assert report["targets"] == 3

"""Calibration: load-band evidence, verdicts, certificates, due dates."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, make, run_json, status_of
from voltline.domain import calibration_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid


def _scheduled(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR,
        "charge_point_id": rid(network["charge_point"]),
        "scheduled_on": date(2026, 12, 10),
        "technician": "Marta",
        **kw,
    }
    return calibration_ops.schedule_calibration(conn, **values)  # type: ignore[arg-type]


def _reading(
    conn: sqlite3.Connection,
    calibration_id: int,
    load: int,
    indicated: int,
    reference: int = 10_000_000,
) -> Record:
    return calibration_ops.record_reading(
        conn,
        calibration_id,
        actor=ACTOR,
        load_percent=load,
        reference_mwh=reference,
        indicated_mwh=indicated,
    )


def _passed(
    conn: sqlite3.Connection, network: dict[str, Record], performed: date = date(2026, 12, 10)
) -> Record:
    calibration = _scheduled(conn, network)
    calibration_ops.start_calibration(conn, rid(calibration), actor=ACTOR)
    _reading(conn, rid(calibration), 10, 10_050_000)
    _reading(conn, rid(calibration), 50, 9_980_000)
    _reading(conn, rid(calibration), 90, 10_100_000)
    result = calibration_ops.complete_calibration(
        conn, rid(calibration), actor=ACTOR, performed_on=performed
    )
    return result["calibration"]  # type: ignore[return-value]


def test_schedule_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as tolerance:
        _scheduled(conn, network, tolerance_bps=0)
    assert tolerance.value.code == "bad_tolerance"
    with pytest.raises(ValidationError) as interval:
        _scheduled(conn, network, interval_months=61)
    assert interval.value.code == "bad_interval"
    retired = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="CP-CAL-RETIRED",
        status="decommissioned",
    )
    with pytest.raises(StateError) as gone:
        _scheduled(conn, network, charge_point_id=rid(retired))
    assert gone.value.code == "unit_decommissioned"
    first = _scheduled(conn, network, reference_standard="REF-STD-7")
    assert first["status"] == "scheduled" and first["tolerance_bps"] == 200
    with pytest.raises(StateError) as duplicate:
        _scheduled(conn, network)
    assert duplicate.value.code == "calibration_open"


def test_readings_signed_error(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    calibration = _scheduled(conn, network)
    with pytest.raises(StateError, match="record readings"):
        _reading(conn, rid(calibration), 10, 10_000_000)
    calibration_ops.start_calibration(conn, rid(calibration), actor=ACTOR, technician="  Marta  ")
    generous = _reading(conn, rid(calibration), 10, 10_300_000)
    assert generous["error_bps"] == 300
    assert generous["within_tolerance"] == 0
    stingy = _reading(conn, rid(calibration), 50, 9_900_000)
    assert stingy["error_bps"] == -100 and stingy["within_tolerance"] == 1
    with pytest.raises(StateError) as duplicate:
        _reading(conn, rid(calibration), 50, 9_900_000)
    assert duplicate.value.code == "reading_duplicate"
    with pytest.raises(ValidationError) as load:
        _reading(conn, rid(calibration), 101, 10_000_000)
    assert load.value.code == "bad_load_percent"
    with pytest.raises(ValidationError) as energy:
        _reading(conn, rid(calibration), 90, 10_000_000, reference=0)
    assert energy.value.code == "bad_reading_energy"


def test_complete_needs_load_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    calibration = _scheduled(conn, network)
    calibration_ops.start_calibration(conn, rid(calibration), actor=ACTOR)
    _reading(conn, rid(calibration), 50, 10_000_000)
    _reading(conn, rid(calibration), 90, 10_000_000)
    with pytest.raises(StateError) as incomplete:
        calibration_ops.complete_calibration(
            conn, rid(calibration), actor=ACTOR, performed_on=date(2026, 12, 10)
        )
    assert incomplete.value.code == "calibration_incomplete"
    assert "low" in incomplete.value.message
    assert status_of(conn, "meter_calibration", rid(calibration)) == "in_progress"


def test_passed_sets_due_date(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    calibration = _passed(conn, network)
    assert calibration["status"] == "passed"
    assert calibration["max_error_bps"] == 100
    assert calibration["performed_on"] == "2026-12-10"
    assert calibration["due_on"] == "2027-12-10"
    with pytest.raises(StateError, match="complete"):
        calibration_ops.complete_calibration(
            conn, rid(calibration), actor=ACTOR, performed_on=date(2026, 12, 11)
        )


def test_failed_no_due_date(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    calibration = _scheduled(conn, network, tolerance_bps=100)
    calibration_ops.start_calibration(conn, rid(calibration), actor=ACTOR)
    _reading(conn, rid(calibration), 10, 10_000_000)
    _reading(conn, rid(calibration), 50, 10_000_000)
    _reading(conn, rid(calibration), 90, 10_200_000)
    result = calibration_ops.complete_calibration(
        conn, rid(calibration), actor=ACTOR, performed_on=date(2026, 12, 10)
    )
    verdict = result["calibration"]
    assert verdict["status"] == "failed" and verdict["due_on"] is None
    assert result["max_error_bps"] == 200 and result["readings"] == 3
    with pytest.raises(StateError, match="certify"):
        calibration_ops.issue_certificate(
            conn,
            rid(calibration),
            actor=ACTOR,
            certificate_number="CERT-FAIL",
            issuer="Lab",
            issued_on=date(2026, 12, 11),
        )


def test_certificate_lifecycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    calibration = _passed(conn, network)
    with pytest.raises(ValidationError) as blank:
        calibration_ops.issue_certificate(
            conn,
            rid(calibration),
            actor=ACTOR,
            certificate_number=" ",
            issuer="Lab",
            issued_on=date(2026, 12, 11),
        )
    assert blank.value.code == "blank_certificate_number"
    certificate = calibration_ops.issue_certificate(
        conn,
        rid(calibration),
        actor=ACTOR,
        certificate_number="CERT-2026-9",
        issuer="National Lab",
        issued_on=date(2026, 12, 11),
    )
    assert certificate["status"] == "issued"
    assert certificate["expires_on"] == "2027-12-10"
    with pytest.raises(StateError) as duplicate:
        calibration_ops.issue_certificate(
            conn,
            rid(calibration),
            actor=ACTOR,
            certificate_number="CERT-2026-10",
            issuer="National Lab",
            issued_on=date(2026, 12, 12),
        )
    assert duplicate.value.code == "certificate_issued"
    revoked = calibration_ops.revoke_certificate(
        conn, rid(certificate), actor=ACTOR, reason="meter swapped"
    )
    assert revoked["status"] == "revoked"
    assert revoked["revoked_reason"] == "meter swapped"
    with pytest.raises(StateError, match="revoke"):
        calibration_ops.revoke_certificate(conn, rid(certificate), actor=ACTOR, reason="again")


def test_cancel_and_sweep(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    calibration = _scheduled(conn, network)
    cancelled_calibration = calibration_ops.cancel_calibration(
        conn, rid(calibration), actor=ACTOR, reason="unit retired soon"
    )
    assert cancelled_calibration["status"] == "cancelled"
    other = make(
        conn, "charge_point", site_id=rid(network["site"]), serial="CP-CAL-LATE", status="online"
    )
    late = _scheduled(conn, network, charge_point_id=rid(other), scheduled_on=date(2026, 12, 1))
    passed = _passed(conn, network, performed=date(2025, 12, 1))
    calibration_ops.issue_certificate(
        conn,
        rid(passed),
        actor=ACTOR,
        certificate_number="CERT-OLD",
        issuer="Lab",
        issued_on=date(2025, 12, 2),
    )
    swept = calibration_ops.sweep_calibrations(conn, actor=ACTOR, today=date(2026, 12, 15))
    assert swept["marked_missed"] == 1
    assert swept["certificates_expired"] == 1
    assert status_of(conn, "meter_calibration", rid(late)) == "missed"
    again = calibration_ops.sweep_calibrations(conn, actor=ACTOR, today=date(2026, 12, 16))
    assert again["marked_missed"] == 0
    assert again["certificates_expired"] == 0


def test_status_and_due_list(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    before = calibration_ops.calibration_status(
        conn, rid(network["charge_point"]), date(2026, 12, 1)
    )
    assert before["compliant"] is False and before["due_on"] is None
    assert before["drift_history_bps"] == []
    _passed(conn, network, performed=date(2026, 12, 10))
    status = calibration_ops.calibration_status(
        conn, rid(network["charge_point"]), date(2027, 11, 20)
    )
    assert status["compliant"] is True and status["last_verdict"] == "passed"
    assert status["days_until_due"] == 20
    assert status["drift_history_bps"] == [100]
    due = calibration_ops.calibrations_due(conn, date(2027, 11, 20), within_days=60)
    assert due["due_count"] == 1 and due["already_overdue"] == 0
    entry = due["due"][0]  # type: ignore[index]
    assert entry["due_on"] == "2027-12-10" and entry["days_until_due"] == 20
    overdue = calibration_ops.calibrations_due(conn, date(2028, 1, 5))
    assert overdue["already_overdue"] == 1
    with pytest.raises(ValidationError) as negative:
        calibration_ops.calibrations_due(conn, date(2027, 1, 1), within_days=-1)
    assert negative.value.code == "bad_within_days"


def test_calibration_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    passed = _passed(conn, network)
    calibration_ops.issue_certificate(
        conn,
        rid(passed),
        actor=ACTOR,
        certificate_number="CERT-RPT",
        issuer="Lab",
        issued_on=date(2026, 12, 11),
    )
    other = make(
        conn, "charge_point", site_id=rid(network["site"]), serial="CP-CAL-RPT", status="online"
    )
    failed = _scheduled(conn, network, charge_point_id=rid(other), tolerance_bps=50)
    calibration_ops.start_calibration(conn, rid(failed), actor=ACTOR)
    _reading(conn, rid(failed), 10, 10_100_000)
    _reading(conn, rid(failed), 50, 10_000_000)
    _reading(conn, rid(failed), 90, 10_000_000)
    calibration_ops.complete_calibration(
        conn, rid(failed), actor=ACTOR, performed_on=date(2026, 12, 12)
    )
    report = calibration_ops.calibration_report(conn, *DECEMBER)
    assert report["calibrations"] == 2
    assert report["by_status"] == {"passed": 1, "failed": 1}
    assert report["pass_permille"] == 500
    assert report["worst_error_bps"] == 100
    assert report["certificates_issued"] == 1
    empty = calibration_ops.calibration_report(conn, date(2026, 11, 1), date(2026, 11, 30))
    assert empty["calibrations"] == 0
    assert empty["average_max_error_bps"] is None


def test_calibration_cli_round_trip(db_path: Path, cli_network: dict[str, int]) -> None:
    scheduled = cli_json(
        db_path,
        "meter-calibration",
        "schedule",
        "--charge-point-id",
        "1",
        "--scheduled-on",
        "2026-12-10",
    )
    calibration_id = str(scheduled["id"])
    cli_json(db_path, "meter-calibration", "start", calibration_id)
    for load, indicated in ((10, "10050000"), (50, "9980000"), (90, "10100000")):
        cli_json(
            db_path,
            "meter-calibration",
            "record-reading",
            calibration_id,
            "--load-percent",
            str(load),
            "--reference-mwh",
            "10000000",
            "--indicated-mwh",
            indicated,
        )
    verdict = cli_json(
        db_path, "meter-calibration", "complete", calibration_id, "--performed-on", "2026-12-10"
    )
    assert verdict["calibration"]["status"] == "passed"
    certificate = cli_json(
        db_path,
        "meter-calibration",
        "issue-certificate",
        calibration_id,
        "--certificate-number",
        "CERT-CLI",
        "--issuer",
        "Lab",
        "--issued-on",
        "2026-12-11",
    )
    assert certificate["expires_on"] == "2027-12-10"
    status = cli_json(db_path, "charge-point", "calibration-status", "1", "--today", "2027-06-01")
    assert status["compliant"] is True
    report = cli_json(
        db_path, "meter-calibration", "report", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert report["pass_permille"] == 1000


def test_calibration_trend_empty_estate(conn: sqlite3.Connection) -> None:
    calibration_trend = calibration_ops.calibration_trend(conn, *DECEMBER)
    assert calibration_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert calibration_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert calibration_trend["period_days"] == 31
    assert calibration_trend["calibrations_current"] == 0
    assert calibration_trend["calibrations_delta"] == 0
    assert calibration_trend["pass_permille_current"] == 0
    assert calibration_trend["pass_permille_delta"] == 0
    assert calibration_trend["certificates_issued_current"] == 0
    assert calibration_trend["certificates_issued_delta"] == 0
    assert calibration_trend["metrics_up"] == 0
    assert calibration_trend["metrics_down"] == 0
    assert calibration_trend["metrics_flat"] == 3


def test_calibration_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as calibration_trend_refusal:
        calibration_ops.calibration_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert calibration_trend_refusal.value.code == "bad_period"


def test_calibration_trend_cli(db_path: Path) -> None:
    calibration_trend_code, calibration_trend_payload, calibration_trend_err = run_json(
        db_path, "meter-calibration", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert calibration_trend_code == 0, calibration_trend_err
    assert isinstance(calibration_trend_payload, dict)
    assert calibration_trend_payload["period_days"] == 31
    assert calibration_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert calibration_trend_payload["metrics_flat"] == 3

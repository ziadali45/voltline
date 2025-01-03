"""Calibration: load-band evidence, verdicts, certificates, due dates."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, make, status_of
from voltline.domain import calibration_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _scheduled(conn: sqlite3.Connection, network: dict[str, Record],
               **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "charge_point_id": rid(network["charge_point"]),
        "scheduled_on": date(2026, 12, 10), "technician": "Marta"}
    values.update(kw)
    return calibration_ops.schedule_calibration(conn, **values)  # type: ignore[arg-type]


def _reading(conn: sqlite3.Connection, calibration_id: int, load: int,
             indicated: int, reference: int = 10_000_000) -> Record:
    return calibration_ops.record_reading(
        conn, calibration_id, actor=ACTOR, load_percent=load,
        reference_mwh=reference, indicated_mwh=indicated)


def _passed(conn: sqlite3.Connection, network: dict[str, Record],
            performed: date = date(2026, 12, 10)) -> Record:
    calibration = _scheduled(conn, network)
    calibration_ops.start_calibration(conn, rid(calibration), actor=ACTOR)
    _reading(conn, rid(calibration), 10, 10_050_000)
    _reading(conn, rid(calibration), 50, 9_980_000)
    _reading(conn, rid(calibration), 90, 10_100_000)
    result = calibration_ops.complete_calibration(
        conn, rid(calibration), actor=ACTOR, performed_on=performed)
    return result["calibration"]  # type: ignore[return-value]


def test_schedule_guards(conn: sqlite3.Connection,
                         network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as tolerance:
        _scheduled(conn, network, tolerance_bps=0)
    assert tolerance.value.code == "bad_tolerance"
    with pytest.raises(ValidationError) as interval:
        _scheduled(conn, network, interval_months=61)
    assert interval.value.code == "bad_interval"
    retired = make(conn, "charge_point", site_id=rid(network["site"]),
                   serial="CP-CAL-RETIRED", status="decommissioned")
    with pytest.raises(StateError) as gone:
        _scheduled(conn, network, charge_point_id=rid(retired))
    assert gone.value.code == "unit_decommissioned"
    first = _scheduled(conn, network, reference_standard="REF-STD-7")
    assert first["status"] == "scheduled" and first["tolerance_bps"] == 200
    with pytest.raises(StateError) as duplicate:
        _scheduled(conn, network)
    assert duplicate.value.code == "calibration_open"


def test_readings_compute_signed_error(conn: sqlite3.Connection,
                                       network: dict[str, Record]) -> None:
    calibration = _scheduled(conn, network)
    with pytest.raises(StateError, match="record readings"):
        _reading(conn, rid(calibration), 10, 10_000_000)
    calibration_ops.start_calibration(conn, rid(calibration), actor=ACTOR,
                                      technician="  Marta  ")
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


def test_complete_requires_all_load_bands(conn: sqlite3.Connection,
                                         network: dict[str, Record]) -> None:
    calibration = _scheduled(conn, network)
    calibration_ops.start_calibration(conn, rid(calibration), actor=ACTOR)
    _reading(conn, rid(calibration), 50, 10_000_000)
    _reading(conn, rid(calibration), 90, 10_000_000)
    with pytest.raises(StateError) as incomplete:
        calibration_ops.complete_calibration(
            conn, rid(calibration), actor=ACTOR,
            performed_on=date(2026, 12, 10))
    assert incomplete.value.code == "calibration_incomplete"
    assert "low" in incomplete.value.message
    assert status_of(conn, "meter_calibration", rid(calibration)) \
        == "in_progress"


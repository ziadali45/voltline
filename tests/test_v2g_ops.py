"""V2G: enrolment guards, SoC floor, earnings payout."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, make
from voltline.domain import v2g_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _enrolled(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    vehicle = make(conn, "vehicle", customer_id=rid(network["customer"]))
    enrolment_values: dict[str, object] = {
        "actor": ACTOR,
        "customer_id": rid(network["customer"]),
        "vehicle_id": rid(vehicle),
        "min_soc_percent": 40,
        "max_discharge_kw": 10,
        "price_cents_per_kwh": 30,
        "enrolled_on": date(2026, 12, 1),
        **kw,
    }
    return v2g_ops.enrol_vehicle(conn, **enrolment_values)  # type: ignore[arg-type]


def _active(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    enrolment = _enrolled(conn, network, **kw)
    return v2g_ops.activate_enrolment(conn, rid(enrolment), actor=ACTOR)


def _dispatch(conn: sqlite3.Connection, enrolment: Record, hour: int = 18) -> Record:
    return v2g_ops.schedule_dispatch(
        conn,
        rid(enrolment),
        actor=ACTOR,
        starts_at=datetime(2026, 12, 10, hour, 0, tzinfo=UTC),
        ends_at=datetime(2026, 12, 10, hour + 2, 0, tzinfo=UTC),
        target_kw=7,
    )


def test_enrolment_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as floor:
        _enrolled(conn, network, min_soc_percent=5)
    assert floor.value.code == "bad_soc_floor"
    enrolment = _enrolled(conn, network)
    assert enrolment["status"] == "pending"
    vehicle_id = int(enrolment["vehicle_id"])  # type: ignore[arg-type]
    with pytest.raises(StateError) as duplicate:
        v2g_ops.enrol_vehicle(
            conn,
            actor=ACTOR,
            customer_id=rid(network["customer"]),
            vehicle_id=vehicle_id,
            min_soc_percent=40,
            max_discharge_kw=10,
            price_cents_per_kwh=30,
            enrolled_on=date(2026, 12, 2),
        )
    assert duplicate.value.code == "vehicle_already_enrolled"
    other_vehicle_owner = make(conn, "customer")
    with pytest.raises(StateError) as owner:
        v2g_ops.enrol_vehicle(
            conn,
            actor=ACTOR,
            customer_id=rid(other_vehicle_owner),
            vehicle_id=vehicle_id,
            min_soc_percent=40,
            max_discharge_kw=10,
            price_cents_per_kwh=30,
            enrolled_on=date(2026, 12, 2),
        )
    assert owner.value.code == "vehicle_not_owned"


def test_pause_withdraw(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    enrolment = _active(conn, network)
    dispatch = _dispatch(conn, enrolment)
    paused = v2g_ops.pause_enrolment(conn, rid(enrolment), actor=ACTOR, reason="driver on holiday")
    assert paused["status"] == "paused"
    with pytest.raises(StateError, match="schedule dispatches"):
        _dispatch(conn, enrolment, hour=20)
    v2g_ops.activate_enrolment(conn, rid(enrolment), actor=ACTOR)
    withdrawn = v2g_ops.withdraw_enrolment(
        conn, rid(enrolment), actor=ACTOR, withdrawn_on=date(2026, 12, 20)
    )
    assert withdrawn["status"] == "withdrawn"
    row = conn.execute(
        "SELECT status FROM v2g_dispatches WHERE id = ?", (rid(dispatch),)
    ).fetchone()
    assert row["status"] == "cancelled"


def test_schedule_limits(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    enrolment = _active(conn, network)
    with pytest.raises(StateError) as cap:
        v2g_ops.schedule_dispatch(
            conn,
            rid(enrolment),
            actor=ACTOR,
            starts_at=datetime(2026, 12, 10, 18, 0, tzinfo=UTC),
            ends_at=datetime(2026, 12, 10, 20, 0, tzinfo=UTC),
            target_kw=11,
        )
    assert cap.value.code == "target_above_cap"
    _dispatch(conn, enrolment)
    with pytest.raises(StateError) as overlap:
        _dispatch(conn, enrolment, hour=19)
    assert overlap.value.code == "dispatch_overlap"


def test_soc_floor(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    enrolment = _active(conn, network)
    dispatch = _dispatch(conn, enrolment)
    with pytest.raises(StateError) as at_floor:
        v2g_ops.start_dispatch(conn, rid(dispatch), actor=ACTOR, start_soc_percent=40)
    assert at_floor.value.code == "soc_at_floor"
    v2g_ops.start_dispatch(conn, rid(dispatch), actor=ACTOR, start_soc_percent=80)
    with pytest.raises(StateError) as below:
        v2g_ops.complete_dispatch(
            conn,
            rid(dispatch),
            actor=ACTOR,
            end_soc_percent=35,
            discharged_mwh=10_000_000,
            completed_on=date(2026, 12, 10),
        )
    assert below.value.code == "soc_below_floor"
    with pytest.raises(ValidationError) as rose:
        v2g_ops.complete_dispatch(
            conn,
            rid(dispatch),
            actor=ACTOR,
            end_soc_percent=85,
            discharged_mwh=10_000_000,
            completed_on=date(2026, 12, 10),
        )
    assert rose.value.code == "soc_rose"


def _completed(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    enrolment = _active(conn, network)
    dispatch = _dispatch(conn, enrolment)
    v2g_ops.start_dispatch(conn, rid(dispatch), actor=ACTOR, start_soc_percent=80)
    return v2g_ops.complete_dispatch(
        conn,
        rid(dispatch),
        actor=ACTOR,
        end_soc_percent=55,
        discharged_mwh=10_000_000,
        completed_on=date(2026, 12, 10),
    )


def test_earnings_and_payout(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    completed = _completed(conn, network)
    # 10 kWh discharged at 30 cents/kWh accrues 300 cents.
    assert completed["amount_cents"] == 300
    payout = v2g_ops.pay_earnings(
        conn, customer_id, actor=ACTOR, paid_on=date(2027, 1, 5), payout_reference="V2G-2026-12"
    )
    assert payout["earnings_paid"] == 1
    assert payout["amount_cents"] == 300
    with pytest.raises(StateError) as empty:
        v2g_ops.pay_earnings(
            conn, customer_id, actor=ACTOR, paid_on=date(2027, 1, 6), payout_reference="V2G-AGAIN"
        )
    assert empty.value.code == "nothing_to_pay"


def test_fail_cancel_void(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    enrolment = _active(conn, network)
    first = _dispatch(conn, enrolment, hour=16)
    failed = v2g_ops.fail_dispatch(conn, rid(first), actor=ACTOR, reason="vehicle unplugged")
    assert failed["status"] == "failed"
    second = _dispatch(conn, enrolment, hour=18)
    cancelled = v2g_ops.cancel_dispatch(conn, rid(second), actor=ACTOR)
    assert cancelled["status"] == "cancelled"
    completed = _completed(conn, network)
    voided = v2g_ops.void_earning(conn, int(completed["earning_id"]), actor=ACTOR)  # type: ignore[arg-type]
    assert voided["status"] == "void"


def test_summary_upcoming_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    enrolment = _active(conn, network)
    dispatch = _dispatch(conn, enrolment)
    v2g_ops.start_dispatch(conn, rid(dispatch), actor=ACTOR, start_soc_percent=80)
    v2g_ops.complete_dispatch(
        conn,
        rid(dispatch),
        actor=ACTOR,
        end_soc_percent=55,
        discharged_mwh=10_000_000,
        completed_on=date(2026, 12, 10),
    )
    _dispatch(conn, enrolment, hour=20)
    summary = v2g_ops.enrolment_summary(conn, rid(enrolment), date(2026, 12, 11))
    assert summary["discharged_mwh"] == 10_000_000
    assert summary["accrued_cents"] == 300
    upcoming = v2g_ops.upcoming_dispatches(conn, date(2026, 12, 10), within_days=7)
    assert upcoming["dispatch_count"] == 1
    assert upcoming["target_kw"] == 7
    report = v2g_ops.v2g_report(conn, date(2026, 12, 1), date(2026, 12, 31))
    assert report["dispatches"] == 2
    assert report["completion_permille"] == 1000
    assert report["accrued_cents"] == 300


def test_v2g_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    vehicle = cli_json(
        db_path,
        "vehicle",
        "create",
        "--customer-id",
        "1",
        "--plate",
        "V2G-1",
        "--battery-capacity-kwh",
        "75",
        "--max-charge-kw",
        "120",
        "--connector-standard",
        "ccs",
    )
    enrolment = cli_json(
        db_path,
        "v2g-enrolment",
        "enrol",
        "--customer-id",
        "1",
        "--vehicle-id",
        str(vehicle["id"]),
        "--min-soc-percent",
        "40",
        "--max-discharge-kw",
        "10",
        "--price-cents-per-kwh",
        "30",
        "--enrolled-on",
        "2026-12-01",
    )
    enrolment_id = str(enrolment["id"])
    cli_json(db_path, "v2g-enrolment", "activate", enrolment_id)
    dispatch = cli_json(
        db_path,
        "v2g-enrolment",
        "schedule",
        enrolment_id,
        "--starts-at",
        "2026-12-10T18:00:00Z",
        "--ends-at",
        "2026-12-10T20:00:00Z",
        "--target-kw",
        "7",
    )
    dispatch_id = str(dispatch["id"])
    cli_json(db_path, "v2g-dispatch", "start", dispatch_id, "--start-soc-percent", "80")
    completed = cli_json(
        db_path,
        "v2g-dispatch",
        "complete",
        dispatch_id,
        "--end-soc-percent",
        "55",
        "--discharged-mwh",
        "10000000",
        "--completed-on",
        "2026-12-10",
    )
    assert completed["amount_cents"] == 300
    payout = cli_json(
        db_path,
        "customer",
        "pay-v2g-earnings",
        "1",
        "--paid-on",
        "2027-01-05",
        "--payout-reference",
        "V2G-1",
    )
    assert payout["amount_cents"] == 300


def test_v2g_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as power:
        _enrolled(conn, network, max_discharge_kw=0)
    assert power.value.code == "bad_discharge_kw"
    with pytest.raises(ValidationError) as price:
        _enrolled(conn, network, price_cents_per_kwh=0)
    assert price.value.code == "bad_v2g_price"
    enrolment = _active(conn, network)
    with pytest.raises(ValidationError) as window:
        v2g_ops.schedule_dispatch(
            conn,
            rid(enrolment),
            actor=ACTOR,
            starts_at=datetime(2026, 12, 10, 19, 0, tzinfo=UTC),
            ends_at=datetime(2026, 12, 10, 18, 0, tzinfo=UTC),
            target_kw=5,
        )
    assert window.value.code == "bad_dispatch_window"
    with pytest.raises(ValidationError) as target:
        v2g_ops.schedule_dispatch(
            conn,
            rid(enrolment),
            actor=ACTOR,
            starts_at=datetime(2026, 12, 10, 18, 0, tzinfo=UTC),
            ends_at=datetime(2026, 12, 10, 19, 0, tzinfo=UTC),
            target_kw=0,
        )
    assert target.value.code == "bad_target_kw"
    dispatch = _dispatch(conn, enrolment)
    with pytest.raises(ValidationError) as soc:
        v2g_ops.start_dispatch(conn, rid(dispatch), actor=ACTOR, start_soc_percent=101)
    assert soc.value.code == "bad_soc"

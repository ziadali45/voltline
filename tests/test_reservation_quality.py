"""Reservation and customer quality insights over seeded bookings."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

import pytest

from conftest import ACTOR, DEC, completed_session, make, second_connector
from voltline.domain import charging, customer_quality, reservation_quality, reservations
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _booking(conn: sqlite3.Connection, network: dict[str, Record],
             customer: Record, starts: datetime, ends: datetime,
             status: str = "booked", hold_fee: int = 0,
             connector: Record | None = None) -> Record:
    return make(
        conn, "reservation", connector_id=rid(connector or network["connector"]),
        customer_id=rid(customer), starts_at=starts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        ends_at=ends.strftime("%Y-%m-%dT%H:%M:%SZ"), status=status, hold_fee_cents=hold_fee)


def _vehicle_session(conn: sqlite3.Connection, network: dict[str, Record],
                     vehicle: Record, day: int, end_meter: int,
                     hours: int = 1) -> Record:
    vehicle_started = datetime(2026, 12, day, 10, 0, tzinfo=UTC)
    vehicle_session = charging.start_session(
        conn, actor=ACTOR, connector_id=rid(network["connector"]), tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]), vehicle_id=rid(vehicle), start_meter_mwh=1_000_000,
        started_at=vehicle_started)
    return charging.stop_session(
        conn, rid(vehicle_session), actor=ACTOR, end_meter_mwh=end_meter,
        ended_at=vehicle_started + timedelta(hours=hours))


def test_no_show_risk(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    risky = make(conn, "customer")
    for day, status in ((20, "no_show"), (21, "no_show"), (22, "cancelled"),
                        (23, "cancelled"), (24, "completed")):
        _booking(conn, network, risky, datetime(2026, 12, day, 10, tzinfo=UTC),
                 datetime(2026, 12, day, 11, tzinfo=UTC), status=status)
    risky_booking = reservations.book_reservation(
        conn, actor=ACTOR, connector_id=rid(network["connector"]), customer_id=rid(risky),
        starts_at=datetime(2026, 12, 26, 10, tzinfo=UTC),
        ends_at=datetime(2026, 12, 26, 15, tzinfo=UTC))
    safe = make(conn, "customer")
    _booking(conn, network, safe, datetime(2026, 12, 20, 10, tzinfo=UTC),
             datetime(2026, 12, 20, 11, tzinfo=UTC), status="completed",
             connector=second_connector(conn, network, label="SAFE"))
    safe_plug = second_connector(conn, network, label="SAFE2")
    safe_booking = reservations.book_reservation(
        conn, actor=ACTOR, connector_id=rid(safe_plug), customer_id=rid(safe),
        starts_at=datetime(2026, 12, 27, 10, tzinfo=UTC), hold_fee_cents=500,
        ends_at=datetime(2026, 12, 27, 11, tzinfo=UTC))
    far_plug = second_connector(conn, network, label="FAR")
    far_booking = reservations.book_reservation(
        conn, actor=ACTOR, connector_id=rid(far_plug), customer_id=rid(safe),
        starts_at=datetime(2027, 1, 5, 10, tzinfo=UTC),
        ends_at=datetime(2027, 1, 5, 11, tzinfo=UTC), hold_fee_cents=600)
    assert far_booking["status"] == "booked"
    report = reservation_quality.no_show_risk(
        conn, datetime(2026, 12, 26, 9, tzinfo=UTC), horizon_hours=48)
    assert report["upcoming_bookings"] == 2
    assert report["tier_counts"] == {"high": 1, "medium": 0, "low": 1}
    assert report["horizon_hours"] == 48
    riskiest = report["bookings"][0]
    assert riskiest["reservation_id"] == rid(risky_booking)
    assert riskiest["risk_score"] == 100 and riskiest["risk_tier"] == "high"
    assert set(riskiest["factors"]) == {
        "past_no_shows", "no_hold_fee", "long_booking", "starts_soon",
        "repeat_cancellations"}
    safest = report["bookings"][1]
    assert safest["reservation_id"] == rid(safe_booking)
    assert safest["risk_score"] == 0 and safest["risk_tier"] == "low"
    with pytest.raises(ValidationError):
        reservation_quality.no_show_risk(
            conn, datetime(2026, 12, 26, 9, tzinfo=UTC), horizon_hours=0)


def test_booking_cadence(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    regular = network["customer"]
    second_plug = second_connector(conn, network, label="CAD")
    for day, status, plug in ((2, "completed", network["connector"]),
                              (9, "completed", second_plug),
                              (16, "no_show", network["connector"]),
                              (23, "booked", second_plug)):
        _booking(conn, network, regular,
                 datetime(2026, 12, day, 10, tzinfo=UTC),
                 datetime(2026, 12, day, 12, tzinfo=UTC), status=status,
                 hold_fee=250, connector=plug)
    occasional = make(conn, "customer")
    _booking(conn, network, occasional, datetime(2026, 12, 5, 9, tzinfo=UTC),
             datetime(2026, 12, 5, 10, tzinfo=UTC), status="cancelled")
    cadence = reservation_quality.booking_cadence(conn, *DEC)
    assert cadence["bookings"] == 5 and cadence["customer_count"] == 2
    top = cadence["customers"][0]
    assert top["customer_id"] == rid(regular)
    assert top["bookings"] == 4
    assert top["completed"] == 2 and top["no_show"] == 1
    assert top["booked"] == 1
    assert top["distinct_connectors"] == 2
    assert top["duration_minutes"] == 480
    assert top["average_duration_milli_minutes"] == 120_000
    assert top["hold_fee_cents"] == 1000
    assert top["mean_gap_milli_days"] == 7000 and top["no_show_permille"] == 250
    second = cadence["customers"][1]
    assert second["bookings"] == 1
    assert second["mean_gap_milli_days"] == 0
    assert second["cancelled"] == 1


def test_hold_fee_refund_preview(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    customer = network["customer"]
    full = _booking(conn, network, customer,
                    datetime(2026, 12, 27, 10, tzinfo=UTC),
                    datetime(2026, 12, 27, 11, tzinfo=UTC), hold_fee=1000)
    half = _booking(conn, network, customer,
                    datetime(2026, 12, 26, 20, tzinfo=UTC),
                    datetime(2026, 12, 26, 21, tzinfo=UTC), hold_fee=999,
                    connector=second_connector(conn, network, label="HALF"))
    late = _booking(conn, network, customer,
                    datetime(2026, 12, 26, 11, tzinfo=UTC),
                    datetime(2026, 12, 26, 12, tzinfo=UTC), hold_fee=1000,
                    connector=second_connector(conn, network, label="LATE"))
    done = _booking(conn, network, customer,
                    datetime(2026, 12, 20, 10, tzinfo=UTC),
                    datetime(2026, 12, 20, 11, tzinfo=UTC),
                    status="completed", hold_fee=1000,
                    connector=second_connector(conn, network, label="DONE"))
    moment = datetime(2026, 12, 26, 9, tzinfo=UTC)
    full_preview = reservation_quality.hold_fee_refund_preview(
        conn, rid(full), moment)
    assert full_preview["verdict"] == "full_refund"
    assert full_preview["refund_cents"] == 1000 and full_preview["retained_cents"] == 0
    assert full_preview["minutes_until_start"] == 25 * 60
    half_preview = reservation_quality.hold_fee_refund_preview(
        conn, rid(half), moment)
    assert half_preview["verdict"] == "half_refund"
    assert half_preview["refund_cents"] == 500 and half_preview["retained_cents"] == 499
    late_preview = reservation_quality.hold_fee_refund_preview(
        conn, rid(late), moment)
    assert late_preview["verdict"] == "no_refund" and late_preview["refund_cents"] == 0
    done_preview = reservation_quality.hold_fee_refund_preview(
        conn, rid(done), moment)
    assert done_preview["verdict"] == "not_refundable"
    assert "completed" in done_preview["reason"]


def test_dormancy_risk(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    recent_session = completed_session(conn, network, day=20)
    assert recent_session["status"] == "completed"
    dormant = make(conn, "customer", joined_on="2026-08-01")
    dormant_plug = rid(network["connector"])
    started = charging.start_session(
        conn, actor=ACTOR, connector_id=dormant_plug, tariff_id=rid(network["tariff"]),
        customer_id=rid(dormant), start_meter_mwh=1_000_000,
        started_at=datetime(2026, 9, 1, 10, 0, tzinfo=UTC))
    charging.stop_session(conn, rid(started), actor=ACTOR, end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 9, 1, 11, 0, tzinfo=UTC))
    never = make(conn, "customer", joined_on="2026-11-01")
    closed_customer = make(conn, "customer", status="closed")
    assert closed_customer["status"] == "closed"
    report = customer_quality.dormancy_risk(
        conn, date(2026, 12, 25), dormant_days=90)
    assert report["customers_considered"] == 3 and report["excluded_closed"] == 1
    assert report["tier_counts"] == {"dormant": 1, "watch": 0,
                                      "active": 1, "no_activity": 1}
    by_id = {row["customer_id"]: row for row in report["customers"]}
    assert by_id[rid(dormant)]["tier"] == "dormant"
    assert by_id[rid(dormant)]["days_since_activity"] == 115
    assert by_id[rid(network["customer"])]["tier"] == "active"
    assert by_id[rid(network["customer"])]["days_since_activity"] == 5
    assert by_id[rid(never)]["tier"] == "no_activity"
    assert by_id[rid(never)]["joined_days_ago"] == 54
    assert report["customers"][0]["customer_id"] == rid(dormant)
    with pytest.raises(ValidationError):
        customer_quality.dormancy_risk(conn, date(2026, 12, 25),
                                       dormant_days=6)


def test_credit_limit_recommendation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tight = make(conn, "customer", credit_limit_cents=1000)
    completed_session(conn, network, day=10, customer=tight)
    advice = customer_quality.credit_limit_recommendation(conn, rid(tight))
    assert advice["completed_sessions"] == 1 and advice["average_session_cents"] == 950
    assert advice["balance_cents"] == 950
    assert advice["utilisation_permille"] == 950
    assert advice["target_headroom_cents"] == 19_000
    assert advice["recommended_limit_cents"] == 19_000
    assert advice["action"] == "increase" and advice["overdue_invoices"] == 0
    roomy = network["customer"]
    roomy_session = completed_session(conn, network, day=11)
    assert roomy_session["amount_cents"] == 950
    roomy_advice = customer_quality.credit_limit_recommendation(
        conn, rid(roomy))
    assert roomy_advice["current_limit_cents"] == 100_000
    assert roomy_advice["recommended_limit_cents"] == 19_000
    assert roomy_advice["action"] == "reduce_review"
    suspended = make(conn, "customer", credit_limit_cents=5000,
                     status="suspended")
    suspended_advice = customer_quality.credit_limit_recommendation(
        conn, rid(suspended))
    assert suspended_advice["completed_sessions"] == 0
    assert suspended_advice["recommended_limit_cents"] == 1000
    assert suspended_advice["action"] == "reduce_review"


def test_vehicle_efficiency(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fast_vehicle = make(conn, "vehicle", customer_id=rid(network["customer"]),
                        max_charge_kw=100, battery_capacity_kwh=50)
    _vehicle_session(conn, network, fast_vehicle, 10, 21_000_000)
    _vehicle_session(conn, network, fast_vehicle, 11, 11_000_000)
    slow_vehicle = make(conn, "vehicle", customer_id=rid(network["customer"]),
                        max_charge_kw=None,
                        battery_capacity_kwh=None, plate="SLOW-1")
    _vehicle_session(conn, network, slow_vehicle, 12, 6_000_000, hours=2)
    vehicleless = completed_session(conn, network, day=13)
    assert vehicleless["vehicle_id"] is None
    report = customer_quality.vehicle_efficiency(conn, *DEC)
    assert report["vehicle_count"] == 2 and report["sessions"] == 3
    assert report["energy_mwh"] == 35_000_000
    fast = report["vehicles"][0]
    assert fast["vehicle_id"] == rid(fast_vehicle)
    assert fast["sessions"] == 2 and fast["energy_mwh"] == 30_000_000
    assert fast["duration_minutes"] == 120
    assert fast["average_session_energy_mwh"] == 15_000_000
    assert fast["average_power_milli_kw"] == 15_000
    assert fast["acceptance_use_permille"] == 150
    assert fast["energy_per_battery_permille"] == 600 and fast["revenue_cents"] == 1450
    slow = report["vehicles"][1]
    assert slow["vehicle_id"] == rid(slow_vehicle)
    assert slow["average_power_milli_kw"] == 2500 and slow["acceptance_use_permille"] is None
    assert slow["energy_per_battery_permille"] is None

"""Session mix reports: linkage, payer and value shape."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, issued_invoice, make, start_session
from voltline.domain import charging, session_mix, session_patterns
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_session_linkage_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    completed_session(
        conn,
        network,
        day=3,
        external_id="EXT-LINK-1",
        partner=make(conn, "roaming_partner", name="Link Partner"),
    )
    issued_invoice(conn, network, day=4)
    link_vehicle = make(conn, "vehicle", customer_id=rid(network["customer"]), plate="LINK-1")
    link_started = start_session(
        conn,
        network,
        vehicle_id=rid(link_vehicle),
        started_at=datetime(2026, 12, 5, 10, tzinfo=UTC),
    )
    charging.stop_session(
        conn,
        rid(link_started),
        actor=ACTOR,
        end_meter_mwh=11_000_000,
        ended_at=datetime(2026, 12, 5, 11, tzinfo=UTC),
    )
    link_report = session_mix.linkage_mix(conn, *DEC)
    assert link_report["sessions"] == 3
    assert link_report["with_external_id"] == 1
    assert link_report["with_invoice"] == 1
    assert link_report["with_vehicle"] == 1
    assert link_report["with_customer"] == 2
    assert link_report["with_partner"] == 1
    assert link_report["vehicle_permille"] == 333
    assert link_report["with_reservation"] == 0
    assert "EXT-LINK-1" not in str(link_report)


def test_session_payer_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    completed_session(conn, network, day=26)
    completed_session(conn, network, day=27, end_meter=11_000_000)
    payer_partner = make(conn, "roaming_partner", name="Payer Partner")
    completed_session(conn, network, day=28, partner=payer_partner)
    payer_report = session_mix.payer_mix(conn, *DEC)
    payer_by_label = {row["payer"]: row for row in payer_report["payers"]}
    assert payer_by_label["customer"]["sessions"] == 2
    assert payer_by_label["customer"]["amount_cents"] == 1450
    assert payer_by_label["customer"]["share_permille"] == 667
    assert payer_by_label["roaming"]["sessions"] == 1
    assert payer_by_label["roaming"]["energy_mwh"] == 20_000_000
    assert payer_by_label["unattributed"]["sessions"] == 0
    assert payer_report["sessions"] == 3


def test_session_value_bands(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    completed_session(conn, network, day=29, end_meter=11_000_000)
    completed_session(conn, network, day=30)
    completed_session(conn, network, day=31, end_meter=41_000_000)
    free_tariff = make(
        conn,
        "tariff",
        name="Free Hour",
        status="active",
        energy_rate_cents_per_kwh=0,
        session_fee_cents=0,
    )
    free_started = start_session(
        conn, network, tariff_id=rid(free_tariff), started_at=datetime(2026, 12, 13, 10, tzinfo=UTC)
    )
    charging.stop_session(
        conn,
        rid(free_started),
        end_meter_mwh=11_000_000,
        actor=ACTOR,
        ended_at=datetime(2026, 12, 13, 11, tzinfo=UTC),
    )
    value_report = session_mix.value_bands(conn, *DEC)
    value_by_band = {row["value_band"]: row for row in value_report["bands"]}
    assert value_by_band["free"]["sessions"] == 1
    assert value_by_band["under_500"]["sessions"] == 0
    assert value_by_band["500_to_999"]["sessions"] == 2
    assert value_by_band["500_to_999"]["amount_cents"] == 1450
    assert value_by_band["1000_to_1999"]["amount_cents"] == 1850
    assert value_by_band["2000_plus"]["sessions"] == 0
    assert value_report["sessions"] == 4
    assert value_report["amount_cents"] == 3300


def test_session_weekday_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=7, end_meter=21_000_000)
    completed_session(conn, network, day=14, end_meter=11_000_000)
    completed_session(conn, network, day=12, end_meter=16_000_000)
    sday_report = session_patterns.weekday_profile(conn, *DEC)
    sday_by_label = {row["weekday"]: row for row in sday_report["weekdays"]}
    assert sday_by_label["monday"]["sessions"] == 2
    assert sday_by_label["monday"]["energy_mwh"] == 30_000_000
    assert sday_by_label["monday"]["share_permille"] == 667
    assert sday_by_label["saturday"]["sessions"] == 1
    assert sday_by_label["saturday"]["amount_cents"] == 725
    assert sday_by_label["sunday"]["sessions"] == 0
    assert sday_report["busiest_weekday"] == "monday"
    assert sday_report["weekend_sessions"] == 1
    assert sday_report["amount_cents"] == 2175


def test_session_stop_hour_profile(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    completed_session(conn, network, day=15, customer=network["customer"])
    completed_session(conn, network, day=16, end_meter=11_000_000)
    evening_started = start_session(
        conn, network, started_at=datetime(2026, 12, 17, 17, tzinfo=UTC)
    )
    charging.stop_session(
        conn,
        rid(evening_started),
        actor=ACTOR,
        end_meter_mwh=21_000_000,
        idle_minutes=20,
        ended_at=datetime(2026, 12, 17, 18, tzinfo=UTC),
    )
    stop_report = session_patterns.stop_hour_profile(conn, *DEC)
    assert len(stop_report["hours"]) == 24
    assert stop_report["hours"][11]["sessions"] == 2
    assert stop_report["hours"][11]["energy_mwh"] == 30_000_000
    assert stop_report["hours"][18]["idle_minutes"] == 20
    assert stop_report["hours"][18]["idle_permille"] == 1000
    assert stop_report["hours"][3]["sessions"] == 0
    assert stop_report["peak_hour"] == 11
    assert stop_report["sessions"] == 3

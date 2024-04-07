"""Cross-check reports: exposure joined across queues. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session, make, make_campaign
from voltline.domain import cross_checks
from voltline.store import Record, rid


def test_campaign_target_charge_point_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    tgtcp_campaign = make_campaign(conn, "Winter rollout")
    make(conn, "campaign_target", campaign_id=rid(tgtcp_campaign),
            charge_point_id=rid(network["charge_point"]), status="updated")
    tgtcp_offline = make(conn, "charge_point", site_id=rid(network["site"]), vendor="Wallbox",
            max_power_kw=22, status="offline")
    make(conn, "campaign_target", campaign_id=rid(tgtcp_campaign),
            charge_point_id=rid(tgtcp_offline), status="failed")
    tgtcp_faulted = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB",
            max_power_kw=150, status="faulted")
    make(conn, "campaign_target", campaign_id=rid(tgtcp_campaign),
            charge_point_id=rid(tgtcp_faulted), status="pending")
    report = cross_checks.campaign_target_charge_point_status(conn)
    by_tgtcp = {row["charge_point_status"]: row for row in report["statuses"]}
    assert by_tgtcp['online']["charge_points"] == 1
    assert by_tgtcp['online']["targets"] == 1
    assert by_tgtcp['online']["updated"] == 1
    assert by_tgtcp['offline']["targets"] == 1
    assert by_tgtcp['offline']["failed"] == 1
    assert by_tgtcp['faulted']["targets"] == 1
    assert by_tgtcp['faulted']["pending"] == 1
    assert by_tgtcp['maintenance']["charge_points"] == 0
    assert report["targets"] == 3


def test_load_event_reason_site_country(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-10T17:00:00Z",
            ends_at="2026-12-10T19:00:00Z", cap_kw=200, reason="peak_shaving",
            status="completed")
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-11T17:00:00Z",
            ends_at="2026-12-11T17:30:00Z", cap_kw=80, reason="emergency", status="active")
    loadctry_site = make(conn, "site", city="Berlin", country_code="DE",
            timezone="Europe/Berlin", status="maintenance", grid_capacity_kw=700)
    make(conn, "load_event", site_id=rid(loadctry_site), starts_at="2026-12-12T08:00:00Z",
            ends_at="2026-12-12T16:00:00Z", cap_kw=450, reason="grid_signal",
            status="scheduled")
    report = cross_checks.load_event_reason_site_country(conn, *DEC)
    by_loadctry = {row["reason"]: row for row in report["reasons"]}
    assert by_loadctry['peak_shaving']["events"] == 1
    assert by_loadctry['peak_shaving']["duration_minutes"] == 120
    assert by_loadctry['emergency']["events"] == 1
    assert by_loadctry['emergency']["duration_minutes"] == 30
    assert by_loadctry['grid_signal']["events"] == 1
    assert by_loadctry['grid_signal']["countries"] == 1
    assert by_loadctry['grid_signal']["active_site_events"] == 0
    assert by_loadctry['maintenance']["events"] == 0
    assert report["events"] == 3
    assert report["duration_minutes"] == 630


def test_notification_customer_credit_band(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "notification", customer_id=rid(network["customer"]), channel="email",
            template="receipt", status="sent", payload_summary="receipt 950")
    notcred_zero = make(conn, "customer", credit_limit_cents=0, email="zero12b@example.com")
    make(conn, "notification", customer_id=rid(notcred_zero), channel="sms",
            template="dunning", status="failed", payload_summary="balance due")
    make(conn, "customer", credit_limit_cents=10_000, email="mid12b@example.com")
    report = cross_checks.notification_customer_credit_band(conn)
    by_notcred = {row["credit_band"]: row for row in report["bands"]}
    assert by_notcred['200_plus']["customers"] == 1
    assert by_notcred['200_plus']["notifications"] == 1
    assert by_notcred['200_plus']["sent"] == 1
    assert by_notcred['zero']["customers"] == 1
    assert by_notcred['zero']["notifications"] == 1
    assert by_notcred['zero']["failed"] == 1
    assert by_notcred['50_to_199']["customers"] == 1
    assert by_notcred['50_to_199']["notifications"] == 0
    assert report["notifications"] == 2
    assert "balance due" not in str(report)


def test_api_key_customer_balance_band(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "api_key", customer_id=rid(network["customer"]), label="ops console",
            scopes="read,admin", status="active", expires_at="2027-06-01T00:00:00Z")
    keybal_owing = make(conn, "customer", email="owing12@example.com")
    completed_session(conn, network, day=11, customer=keybal_owing)
    make(conn, "api_key", customer_id=rid(keybal_owing), label="fleet sync",
            scopes="read,write", status="active")
    make(conn, "customer", email="quiet12@example.com")
    report = cross_checks.api_key_customer_balance_band(conn)
    by_keybal = {row["balance_band"]: row for row in report["bands"]}
    assert by_keybal['settled']["customers"] == 2
    assert by_keybal['settled']["keys"] == 1
    assert by_keybal['settled']["admin_keys"] == 1
    assert by_keybal['under_10']["customers"] == 1
    assert by_keybal['under_10']["keys"] == 1
    assert by_keybal['under_10']["write_keys"] == 1
    assert by_keybal['100_plus']["customers"] == 0
    assert report["keys"] == 2
    assert "key_hash" not in str(report)


def test_vehicle_customer_credit_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="Tesla", model="Model 3",
            battery_capacity_kwh=82, max_charge_kw=170, connector_standard="ccs")
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="VW", model="ID.4",
            battery_capacity_kwh=55, max_charge_kw=110, connector_standard="ccs")
    vehcred_zero = make(conn, "customer", credit_limit_cents=0, email="zeroveh@example.com")
    make(conn, "vehicle", customer_id=rid(vehcred_zero), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    make(conn, "customer", credit_limit_cents=10_000, email="midveh@example.com")
    report = cross_checks.vehicle_customer_credit_band(conn)
    by_vehcred = {row["credit_band"]: row for row in report["bands"]}
    assert by_vehcred['200_plus']["customers"] == 1
    assert by_vehcred['200_plus']["vehicles"] == 2
    assert by_vehcred['200_plus']["battery_kwh_total"] == 137
    assert by_vehcred['zero']["customers"] == 1
    assert by_vehcred['zero']["vehicles"] == 1
    assert by_vehcred['zero']["battery_kwh_total"] == 30
    assert by_vehcred['50_to_199']["customers"] == 1
    assert by_vehcred['50_to_199']["vehicles"] == 0
    assert report["vehicles"] == 3
    assert report["customers"] == 3

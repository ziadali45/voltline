"""Account insights: credit risk, API keys, cohorts, compatibility."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, make
from voltline.domain import (
    account_cohorts,
    account_insights,
    accounts,
    campaigns,
    customer_insights,
    invoicing,
)
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_credit_risk_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    network_session = completed_session(conn, network, day=10)
    assert network_session["amount_cents"] == 950
    tight = make(conn, "customer", credit_limit_cents=1_000)
    completed_session(conn, network, day=11, customer=tight)
    tight_invoice = invoicing.generate_invoice(
        conn, actor=ACTOR, customer_id=rid(tight), due_days=0,
        period_start=DEC[0], period_end=DEC[1])
    invoicing.issue_invoice(conn, rid(tight_invoice), actor=ACTOR)
    invoicing.sweep_overdue_invoices(conn, actor=ACTOR, today=date(2027, 1, 20))
    over = make(conn, "customer", credit_limit_cents=500)
    completed_session(conn, network, day=12, customer=over)
    make(conn, "customer", status="closed")
    report = account_insights.credit_risk_report(conn, limit=2)
    assert report["customers_considered"] == 3
    assert report["excluded_closed"] == 1
    assert report["tier_counts"] == {
        "over_limit": 1, "high": 1, "medium": 0, "low": 1}
    assert report["truncated"] is True
    assert [row["customer_id"] for row in report["customers"]] == [
        rid(over), rid(tight)]
    assert report["customers"][0]["utilisation_permille"] == 1900
    assert report["customers"][0]["credit_headroom_cents"] == -450
    assert report["customers"][1]["overdue_cents"] == 950
    assert report["customers"][1]["risk_tier"] == "high"
    assert report["total_overdue_cents"] == 950
    with pytest.raises(ValidationError):
        account_insights.credit_risk_report(conn, limit=0)


def test_api_key_expiry_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    key_owner_id = rid(network["customer"])
    accounts.issue_api_key(conn, actor=ACTOR, label="expired-key", customer_id=key_owner_id,
                           expires_at=datetime(2026, 12, 20, tzinfo=UTC))
    accounts.issue_api_key(conn, actor=ACTOR, label="soon-key",
                           customer_id=key_owner_id,
                           scopes=("read", "charge"),
                           expires_at=datetime(2027, 1, 10, tzinfo=UTC))
    accounts.issue_api_key(conn, actor=ACTOR, label="later-key",
                           customer_id=key_owner_id, expires_at=datetime(2027, 3, 1, tzinfo=UTC))
    accounts.issue_api_key(conn, actor=ACTOR, label="forever-key",
                           customer_id=key_owner_id)
    revoked_key = accounts.issue_api_key(
        conn, actor=ACTOR, label="revoked-key", customer_id=key_owner_id)
    accounts.revoke_api_key(conn, rid(revoked_key), actor=ACTOR)
    report = account_insights.api_key_expiry_report(
        conn, datetime(2026, 12, 26, tzinfo=UTC), horizon_days=30)
    assert report["total_keys"] == 5
    assert report["status_counts"] == {"active": 4, "revoked": 1}
    assert report["buckets"] == {
        "expired": 1, "expiring": 1, "later": 1, "never": 1}
    assert [row["label"] for row in report["attention"]] == [
        "expired-key", "soon-key"]
    assert report["attention"][0]["days_remaining"] == -6
    assert report["attention"][1]["days_remaining"] == 15
    assert report["attention"][1]["scopes"] == ["read", "charge"]
    assert report["attention"][0]["key_prefix"].startswith("vlk_")
    assert "key_hash" not in str(report)
    with pytest.raises(ValidationError):
        account_insights.api_key_expiry_report(
            conn, datetime(2026, 12, 26, tzinfo=UTC), horizon_days=366)


def test_api_key_scope_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    owner_id = rid(network["customer"])
    accounts.issue_api_key(conn, actor=ACTOR, label="reader",
                           customer_id=owner_id, scopes=("read",))
    accounts.issue_api_key(conn, actor=ACTOR, label="charger",
                           customer_id=owner_id, scopes=("read", "charge"),
                           expires_at=datetime(2026, 12, 21, tzinfo=UTC))
    accounts.issue_api_key(conn, actor=ACTOR, label="owner-admin",
                           customer_id=owner_id, scopes=("admin", "read"))
    accounts.issue_api_key(conn, actor=ACTOR, label="service-admin",
                           scopes=("admin", "reserve"))
    old_admin_key = accounts.issue_api_key(conn, actor=ACTOR, label="old-admin",
                                     customer_id=owner_id, scopes=("admin",))
    accounts.revoke_api_key(conn, rid(old_admin_key), actor=ACTOR)
    audit = account_cohorts.api_key_scope_audit(
        conn, datetime(2026, 12, 26, tzinfo=UTC))
    assert audit["active_keys"] == 4
    assert audit["status_counts"] == {"active": 4, "revoked": 1, "expired": 0}
    assert audit["scope_counts"] == {
        "read": 3, "charge": 1, "reserve": 1, "admin": 2}
    assert [row["label"] for row in audit["admin_keys"]] == [
        "owner-admin", "service-admin"]
    assert [row["label"] for row in audit["service_keys"]] == ["service-admin"]
    assert [row["label"] for row in audit["expired_but_active"]] == ["charger"]
    assert audit["keys_with_expiry"] == 1
    assert audit["keys_without_expiry"] == 3
    assert {"scopes": ["charge", "read"], "keys": 1} in audit["combinations"]
    assert "key_hash" not in str(audit)


def test_customer_cohort(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    december_a = make(conn, "customer", joined_on="2026-12-05")
    december_b = make(conn, "customer", joined_on="2026-12-20")
    november = make(conn, "customer", joined_on="2026-11-15")
    completed_session(conn, network, day=10, customer=december_a)
    completed_session(conn, network, day=11, customer=december_b)
    completed_session(conn, network, day=12, customer=november)
    accounts.set_customer_status(conn, rid(december_b), "suspended", actor=ACTOR)
    cohort = account_cohorts.customer_cohort(conn, *DEC)
    by_month = {row["cohort"]: row for row in cohort["cohorts"]}
    assert cohort["customers"] == 4
    assert cohort["sessions"] == 3
    assert cohort["revenue_cents"] == 2850
    assert [row["cohort"] for row in cohort["cohorts"]] == [
        "2026-11", "2026-12", "unknown"]
    assert by_month["2026-12"]["customers"] == 2
    assert by_month["2026-12"]["suspended"] == 1
    assert by_month["2026-12"]["sessions"] == 2
    assert by_month["2026-12"]["revenue_per_customer_milli_cents"] == 950_000
    assert by_month["2026-12"]["revenue_per_session_milli_cents"] == 950_000
    assert by_month["2026-12"]["balance_cents"] == 1900
    assert by_month["unknown"]["customers"] == 1
    assert by_month["unknown"]["sessions"] == 0


def test_vehicle_compatibility(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "connector", label="B", standard="type2", max_power_kw=50,
         charge_point_id=rid(network["charge_point"]))
    vehicle = make(conn, "vehicle", customer_id=rid(network["customer"]),
                   connector_standard="ccs", max_charge_kw=120,
                   battery_capacity_kwh=75)
    report = customer_insights.vehicle_compatibility(conn, rid(vehicle))
    assert report["verdict"] == "compatible"
    assert report["matching_connectors"] == 1
    assert report["matching_connectors"] + report["available_connectors"] == 2
    assert report["fastest_connector"]["max_power_kw"] == 150
    assert report["fastest_connector"]["site_code"] == network["site"]["code"]
    assert report["effective_power_kw"] == 120
    assert report["estimated_10_to_80_minutes"] == 27
    assert report["matching_sites"][0]["available"] == 1
    assert {row["standard"] for row in report["installed_standards"]} == {
        "ccs", "type2"}
    unknown = make(conn, "vehicle", customer_id=rid(network["customer"]),
                   connector_standard=None, plate="UNKNOWN-1")
    unknown_report = customer_insights.vehicle_compatibility(conn, rid(unknown))
    assert unknown_report["verdict"] == "unknown_standard"
    assert unknown_report["matching_connectors"] == 0
    assert unknown_report["estimated_10_to_80_minutes"] is None
    chademo = make(conn, "vehicle", customer_id=rid(network["customer"]),
                   connector_standard="chademo", plate="CHADEMO-2")
    chademo_report = customer_insights.vehicle_compatibility(conn, rid(chademo))
    assert chademo_report["verdict"] == "incompatible"


def test_notification_backlog(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    recipient_id = rid(network["customer"])
    sent = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=recipient_id, channel="email",
        template="invoice_ready", payload_summary="Invoice 1")
    campaigns.mark_notification(
        conn, rid(sent), "sent", actor=ACTOR,
        moment=datetime(2026, 12, 26, 9, 30, tzinfo=UTC))
    failed = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=recipient_id,
        channel="email", template="invoice_ready", payload_summary="Invoice 2")
    campaigns.mark_notification(conn, rid(failed), "failed", actor=ACTOR)
    queued_sms = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=recipient_id, channel="sms",
        template="reservation_reminder")
    second_recipient = make(conn, "customer")
    campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=rid(second_recipient), channel="push",
        template="charge_complete")
    backlog = customer_insights.notification_backlog(conn, limit=1)
    assert backlog["total_notifications"] == 4
    assert backlog["status_totals"] == {"sent": 1, "failed": 1, "queued": 2}
    assert backlog["failure_permille"] == 500
    assert backlog["oldest_queued_id"] == rid(queued_sms)
    assert backlog["truncated"] is True
    assert len(backlog["queue"]) == 1
    channels = {row["name"]: row for row in backlog["by_channel"]}
    assert channels["email"] == {"name": "email", "total": 2, "queued": 0,
                                 "sent": 1, "failed": 1}
    assert channels["sms"]["queued"] == 1
    templates = {row["name"]: row for row in backlog["by_template"]}
    assert templates["invoice_ready"]["total"] == 2
    assert backlog["queued_by_customer"][0]["queued"] == 1
    with pytest.raises(ValidationError):
        customer_insights.notification_backlog(conn, limit=0)

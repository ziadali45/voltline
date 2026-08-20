"""Cross-support reports: service queues joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    ACTOR,
    DEC,
    api_key_for,
    at,
    expect_rows,
    fault_on,
    load_event_on,
    make,
    make_campaign,
    notification_for,
    ops_key,
    scheduled_job,
    seeded_fault,
    target_on,
    ticket_message,
    ticket_on,
    ticket_to,
)
from voltline.domain import cross_support, faults, support_ops
from voltline.store import Record, rid


def test_fault_status_severity_sources(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    fault_on(
        conn,
        network,
        code="E-FS1",
        severity="critical",
        status="open",
        source="telemetry",
        reported_at="2026-12-10T09:00:00Z",
    )
    fault_on(
        conn,
        network,
        code="E-FS2",
        severity="low",
        status="resolved",
        source="customer",
        reported_at="2026-12-11T09:00:00Z",
    )
    fault_on(
        conn,
        network,
        code="E-FS3",
        severity="medium",
        status="acknowledged",
        source="operator",
        reported_at="2026-12-12T09:00:00Z",
    )
    report = cross_support.fault_status_severity_sources(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "fault_status",
        {
            "open": {"faults": 1, "severe": 1, "critical": 1, "telemetry": 1},
            "resolved": {"faults": 1, "customer": 1},
            "acknowledged": {"faults": 1, "operator": 1},
            "closed": {"faults": 0},
        },
        faults=3,
    )


def test_maintenance_technician_status_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    techstat_fault = seeded_fault(conn, rid(network["charge_point"]), "E-TS", "high", at(10, 9))
    techstat_done = scheduled_job(
        conn, network, "Replace fan", estimated=8_000, technician="Ada", fault=techstat_fault
    )
    faults.complete_maintenance(
        conn, rid(techstat_done), actor=ACTOR, actual_cost_cents=9_000, moment=at(11, 14)
    )
    scheduled_job(conn, network, "Inspect cable", day=12, estimated=5_000, technician="Ben")
    techstat_idle = scheduled_job(conn, network, "Paint bay", day=13, estimated=3_000)
    faults.cancel_maintenance(conn, rid(techstat_idle), actor=ACTOR)
    report = cross_support.maintenance_technician_status_faults(conn, *DEC)
    expect_rows(
        report,
        "technicians",
        "technician",
        {
            "Ada": {"jobs": 1, "completed": 1, "severe_linked": 1, "actual_cents": 9000},
            "Ben": {"jobs": 1, "scheduled": 1},
            "unassigned": {"jobs": 1, "cancelled": 1},
        },
        jobs=3,
    )


def test_campaign_target_status_versions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    tgtstat_draft = make_campaign(conn, "Winter rollout")
    target_on(conn, tgtstat_draft, network["charge_point"], status="updated")
    tgtstat_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    target_on(conn, tgtstat_draft, tgtstat_point, status="failed")
    tgtstat_rolling = make(
        conn,
        "firmware_campaign",
        name="Spring rollout",
        target_version="2.1.0",
        status="rolling",
        scheduled_for="2026-12-20",
    )
    target_on(conn, tgtstat_rolling, network["charge_point"], status="pending")
    report = cross_support.campaign_target_status_versions(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "target_status",
        {
            "updated": {"targets": 1, "versions": 1, "draft_campaigns": 1},
            "failed": {"targets": 1, "campaigns": 1},
            "pending": {"targets": 1, "rolling_campaigns": 1},
            "updating": {"targets": 0},
        },
        targets=3,
    )


def test_notification_channel_status_customers(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    chanstat_suspended = make(conn, "customer", status="suspended", email="held11b@example.com")
    make(
        conn,
        "notification",
        customer_id=rid(chanstat_suspended),
        channel="sms",
        template="dunning",
        status="failed",
        payload_summary="balance due",
    )
    notification_for(
        conn,
        network,
        channel="push",
        template="receipt",
        status="queued",
        payload_summary="receipt 950",
    )
    report = cross_support.notification_channel_status_customers(conn)
    expect_rows(
        report,
        "channels",
        "channel",
        {
            "email": {"notifications": 1, "sent": 1, "active_customers": 1},
            "sms": {"notifications": 1, "failed": 1, "suspended_customers": 1},
            "push": {"notifications": 1, "queued": 1},
        },
        notifications=3,
        hidden=("balance due",),
    )


def test_customer_status_api_key_scopes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ops_key(conn, network, expires_at="2027-06-01T00:00:00Z")
    api_key_for(conn, network, label="dashboard", scopes="read", status="revoked")
    custkey_suspended = make(conn, "customer", status="suspended", email="parked11@example.com")
    make(
        conn,
        "api_key",
        customer_id=rid(custkey_suspended),
        label="fleet sync",
        scopes="read,write",
        status="active",
    )
    make(conn, "customer", status="closed", email="gone11b@example.com")
    report = cross_support.customer_status_api_key_scopes(conn)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {"customers": 1, "keys": 2, "admin_keys": 1, "revoked_keys": 1},
            "suspended": {"customers": 1, "keys": 1, "write_keys": 1},
            "closed": {"customers": 1, "keys": 0},
        },
        keys=3,
        hidden=("key_hash",),
    )


def test_load_event_site_status_reason(
    conn: sqlite3.Connection, network: dict[str, Record], peak_event: Record
) -> None:
    load_event_on(
        conn,
        network,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T18:00:00Z",
        cap_kw=80,
        reason="emergency",
        status="active",
    )
    loadstat_site = make(conn, "site", status="maintenance", grid_capacity_kw=700, city="Hull")
    make(
        conn,
        "load_event",
        site_id=rid(loadstat_site),
        starts_at="2026-12-12T08:00:00Z",
        ends_at="2026-12-12T16:00:00Z",
        cap_kw=450,
        reason="grid_signal",
        status="scheduled",
    )
    report = cross_support.load_event_site_status_reason(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "site_status",
        {
            "active": {
                "sites": 1,
                "events": 2,
                "cap_kw_total": 280,
                "peak_shaving_events": 1,
                "emergency_events": 1,
            },
            "maintenance": {"sites": 1, "events": 1, "grid_signal_events": 1},
            "planned": {"sites": 0},
        },
        events=3,
    )


def test_ticket_priority_status_message_load(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    prioload_critical = ticket_on(
        conn,
        network,
        "cannot_charge",
        "Critical plug failure",
        at(10, 9),
        priority="critical",
        customer=True,
        site=True,
        charge_point=True,
    )
    support_ops.assign_ticket(conn, rid(prioload_critical), actor=ACTOR, assignee="Ada")
    ticket_message(conn, prioload_critical, "agent", "Crew dispatched", at(10, 9, 20))
    prioload_high = ticket_on(
        conn, network, "payment", "Card declined twice", at(10, 9), priority="high", customer=True
    )
    ticket_message(conn, prioload_high, "customer", "Still declined", at(10, 10))
    ticket_to(conn, prioload_high, "triaged")
    support_ops.resolve_ticket(
        conn, rid(prioload_high), actor=ACTOR, resolution="Issuer released hold", at=at(10, 14)
    )
    ticket_on(
        conn, network, "account", "Receipt address", at(11, 9), priority="normal", customer=True
    )
    report = cross_support.ticket_priority_status_message_load(conn, *DEC)
    expect_rows(
        report,
        "priorities",
        "ticket_priority",
        {
            "critical": {
                "tickets": 1,
                "unresolved": 1,
                "responded": 1,
                "awaiting_first_response": 0,
                "messages": 1,
                "agent_replies": 1,
                "customers": 1,
                "sites": 1,
                "charge_points": 1,
                "assignees": 1,
                "unresolved_permille": 1000,
                "messages_per_ticket_milli": 1000,
            },
            "high": {
                "tickets": 1,
                "resolved_or_closed": 1,
                "resolved_late": 1,
                "resolved_on_time": 0,
                "customer_messages": 1,
                "awaiting_first_response": 0,
            },
            "normal": {
                "tickets": 1,
                "unresolved": 1,
                "awaiting_first_response": 1,
                "messages": 0,
                "awaiting_response_permille": 1000,
            },
            "low": {"tickets": 0},
        },
        tickets=3,
        unresolved=2,
        awaiting_first_response=1,
        messages=2,
        hidden=("Critical plug failure", "Crew dispatched", "Still declined"),
    )


def test_ticket_assignee_category_message_load(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    assignload_urgent = ticket_on(
        conn,
        network,
        "cannot_charge",
        "Bay will not energise",
        at(10, 9),
        priority="critical",
        customer=True,
        site=True,
    )
    support_ops.assign_ticket(conn, rid(assignload_urgent), actor=ACTOR, assignee="Ada")
    ticket_to(conn, assignload_urgent, "triaged", "in_progress")
    ticket_message(
        conn, assignload_urgent, "agent", "Checking contactor", at(10, 10), internal=True
    )
    assignload_payment = ticket_on(
        conn, network, "payment", "Duplicate charge", at(10, 11), customer=True
    )
    support_ops.assign_ticket(conn, rid(assignload_payment), actor=ACTOR, assignee="Ada")
    ticket_message(conn, assignload_payment, "customer", "Two charges shown", at(10, 12))
    ticket_to(conn, assignload_payment, "triaged")
    support_ops.resolve_ticket(
        conn, rid(assignload_payment), actor=ACTOR, resolution="Duplicate reversed", at=at(10, 13)
    )
    assignload_connector = ticket_on(
        conn, network, "connector_fault", "Latch damaged", at(11, 9), priority="high", site=True
    )
    support_ops.assign_ticket(conn, rid(assignload_connector), actor=ACTOR, assignee="Ben")
    ticket_to(conn, assignload_connector, "triaged", "in_progress", "waiting_customer")
    ticket_on(conn, network, "account", "Name spelling", at(12, 9), priority="low")
    report = cross_support.ticket_assignee_category_message_load(conn, *DEC)
    expect_rows(
        report,
        "assignees",
        "assignee",
        {
            "Ada": {
                "tickets": 2,
                "critical_or_high": 1,
                "critical": 1,
                "unresolved": 1,
                "resolved_or_closed": 1,
                "cannot_charge": 1,
                "payment": 1,
                "categories": 2,
                "customers": 1,
                "messages": 2,
                "internal_notes": 1,
                "customer_messages": 1,
                "unresolved_permille": 500,
            },
            "Ben": {
                "tickets": 1,
                "critical_or_high": 1,
                "unresolved": 1,
                "connector_fault": 1,
                "messages": 0,
            },
            "unassigned": {"tickets": 1, "critical_or_high": 0, "unresolved": 1},
        },
        tickets=4,
        unresolved=3,
        critical_or_high=2,
        messages=2,
        hidden=("Bay will not energise", "Checking contactor", "Two charges shown"),
    )


def test_ticket_status_linkage_message_load(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    statusload_open = ticket_on(
        conn,
        network,
        "cannot_charge",
        "No power at bay",
        at(10, 9),
        priority="critical",
        customer=True,
        site=True,
        charge_point=True,
    )
    ticket_message(conn, statusload_open, "customer", "Screen is dark", at(10, 9, 5))
    statusload_working = ticket_on(
        conn,
        network,
        "connector_fault",
        "Cable will not release",
        at(10, 10),
        priority="high",
        customer=True,
        site=True,
    )
    ticket_to(conn, statusload_working, "triaged", "in_progress")
    ticket_message(conn, statusload_working, "agent", "Release command sent", at(10, 10, 30))
    statusload_waiting = ticket_on(
        conn, network, "account", "Fleet invoice copy", at(11, 9), customer=True
    )
    ticket_to(conn, statusload_waiting, "triaged", "in_progress", "waiting_customer")
    ticket_message(
        conn, statusload_waiting, "agent", "Waiting on finance", at(11, 10), internal=True
    )
    statusload_resolved = ticket_on(conn, network, "payment", "Anonymous receipt query", at(12, 9))
    ticket_to(conn, statusload_resolved, "triaged")
    support_ops.resolve_ticket(
        conn, rid(statusload_resolved), actor=ACTOR, resolution="Receipt explained", at=at(12, 11)
    )
    report = cross_support.ticket_status_linkage_message_load(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "ticket_status",
        {
            "open": {
                "tickets": 1,
                "critical": 1,
                "customer_linked": 1,
                "site_linked": 1,
                "charge_point_linked": 1,
                "fully_linked": 1,
                "without_first_response": 1,
                "customer_messages": 1,
            },
            "in_progress": {
                "tickets": 1,
                "high": 1,
                "customer_linked": 1,
                "site_linked": 1,
                "charge_point_linked": 0,
                "fully_linked": 0,
                "responded": 1,
                "messages": 1,
            },
            "waiting_customer": {
                "tickets": 1,
                "customer_linked": 1,
                "site_linked": 0,
                "without_first_response": 1,
                "internal_notes": 1,
            },
            "resolved": {
                "tickets": 1,
                "no_customer": 1,
                "customer_linked": 0,
                "without_first_response": 1,
                "messages": 0,
            },
            "closed": {"tickets": 0},
        },
        tickets=4,
        fully_linked=1,
        without_first_response=3,
        messages=3,
        hidden=("No power at bay", "Screen is dark", "Waiting on finance"),
    )


def test_ticket_message_author_ticket_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    authorload_critical = ticket_on(
        conn,
        network,
        "cannot_charge",
        "Charger offline",
        at(10, 9),
        priority="critical",
        customer=True,
        site=True,
        charge_point=True,
    )
    support_ops.assign_ticket(conn, rid(authorload_critical), actor=ACTOR, assignee="Ada")
    ticket_message(conn, authorload_critical, "customer", "No lights at all", at(10, 9, 5))
    ticket_message(conn, authorload_critical, "agent", "Engineer assigned", at(10, 9, 20))
    ticket_message(
        conn, authorload_critical, "agent", "Suspect power board", at(10, 9, 25), internal=True
    )
    authorload_payment = ticket_on(
        conn, network, "payment", "Refund timing", at(10, 10), customer=True
    )
    ticket_message(conn, authorload_payment, "customer", "When will it land", at(10, 10, 5))
    ticket_to(conn, authorload_payment, "triaged")
    support_ops.resolve_ticket(
        conn, rid(authorload_payment), actor=ACTOR, resolution="Refund confirmed", at=at(10, 12)
    )
    ticket_message(conn, authorload_payment, "system", "Case resolved", at(10, 12, 1))
    authorload_connector = ticket_on(
        conn, network, "connector_fault", "Plug overheating", at(11, 9), priority="high", site=True
    )
    support_ops.assign_ticket(conn, rid(authorload_connector), actor=ACTOR, assignee="Ben")
    ticket_message(conn, authorload_connector, "customer", "Handle is hot", at(11, 9, 5))
    ticket_message(
        conn, authorload_connector, "agent", "Quarantine connector", at(11, 9, 20), internal=True
    )
    report = cross_support.ticket_message_author_ticket_outcomes(conn, *DEC)
    expect_rows(
        report,
        "authors",
        "author_kind",
        {
            "customer": {
                "messages": 3,
                "tickets": 3,
                "internal_notes": 0,
                "public_messages": 3,
                "categories": 3,
                "cannot_charge_messages": 1,
                "payment_messages": 1,
                "connector_fault_messages": 1,
                "critical_ticket_messages": 1,
                "high_ticket_messages": 1,
                "unresolved_ticket_messages": 2,
                "resolved_ticket_messages": 1,
                "customers": 1,
                "sites": 1,
                "assignees": 2,
            },
            "agent": {
                "messages": 3,
                "tickets": 2,
                "internal_notes": 2,
                "public_messages": 1,
                "cannot_charge_messages": 2,
                "connector_fault_messages": 1,
                "unresolved_ticket_messages": 3,
                "internal_permille": 667,
                "messages_per_ticket_milli": 1500,
            },
            "system": {
                "messages": 1,
                "tickets": 1,
                "payment_messages": 1,
                "resolved_ticket_messages": 1,
                "unresolved_ticket_messages": 0,
            },
        },
        messages=7,
        internal_notes=2,
        unresolved_ticket_messages=5,
        hidden=("No lights at all", "Suspect power board", "Case resolved"),
    )


def test_customer_status_support_ticket_load(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    custload_urgent = ticket_on(
        conn,
        network,
        "cannot_charge",
        "Session will not start",
        at(10, 9),
        priority="critical",
        customer=True,
        site=True,
        charge_point=True,
    )
    ticket_message(conn, custload_urgent, "agent", "Trying remote reset", at(10, 9, 15))
    custload_payment = ticket_on(
        conn, network, "payment", "Receipt missing", at(10, 11), customer=True
    )
    ticket_message(conn, custload_payment, "customer", "No receipt received", at(10, 11, 5))
    ticket_to(conn, custload_payment, "triaged")
    support_ops.resolve_ticket(
        conn, rid(custload_payment), actor=ACTOR, resolution="Receipt resent", at=at(10, 12)
    )
    make(conn, "customer", email="quiet-active@example.com")
    custload_suspended = make(
        conn, "customer", status="suspended", email="held-support@example.com"
    )
    custload_account = ticket_on(
        conn,
        network,
        "account",
        "Suspension review",
        at(11, 9),
        priority="high",
        customer_id=rid(custload_suspended),
    )
    ticket_to(conn, custload_account, "triaged", "in_progress", "waiting_customer")
    ticket_message(
        conn, custload_account, "agent", "Awaiting payment proof", at(11, 10), internal=True
    )
    make(conn, "customer", status="closed", email="closed-support@example.com")
    report = cross_support.customer_status_support_ticket_load(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {
                "customers": 2,
                "customers_with_tickets": 1,
                "tickets": 2,
                "critical_or_high": 1,
                "unresolved": 1,
                "resolved_or_closed": 1,
                "cannot_charge": 1,
                "payment": 1,
                "categories": 2,
                "sites": 1,
                "awaiting_first_response": 0,
                "messages": 2,
                "internal_notes": 0,
                "affected_customer_permille": 500,
                "tickets_per_customer_milli": 1000,
            },
            "suspended": {
                "customers": 1,
                "customers_with_tickets": 1,
                "tickets": 1,
                "critical_or_high": 1,
                "unresolved": 1,
                "account": 1,
                "awaiting_first_response": 1,
                "messages": 1,
                "internal_notes": 1,
            },
            "closed": {"customers": 1, "tickets": 0, "messages": 0},
        },
        customers=4,
        tickets=3,
        unresolved=2,
        messages=3,
        hidden=("held-support@example.com", "Session will not start", "Awaiting payment proof"),
    )


def test_site_status_support_ticket_pressure(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    siteload_urgent = ticket_on(
        conn,
        network,
        "cannot_charge",
        "Whole row offline",
        at(10, 9),
        priority="critical",
        customer=True,
        site=True,
        charge_point=True,
    )
    ticket_message(conn, siteload_urgent, "agent", "Site visit booked", at(10, 9, 15))
    siteload_access = ticket_on(
        conn, network, "site_access", "Gate code rejected", at(10, 11), customer=True, site=True
    )
    ticket_message(conn, siteload_access, "customer", "Gate will not open", at(10, 11, 5))
    ticket_to(conn, siteload_access, "triaged")
    support_ops.resolve_ticket(
        conn, rid(siteload_access), actor=ACTOR, resolution="Gate code reset", at=at(10, 12)
    )
    siteload_maintenance = make(
        conn, "site", status="maintenance", grid_capacity_kw=700, city="Hull"
    )
    siteload_connector = ticket_on(
        conn,
        network,
        "connector_fault",
        "Damaged holster",
        at(11, 9),
        priority="high",
        site_id=rid(siteload_maintenance),
    )
    ticket_to(conn, siteload_connector, "triaged", "in_progress", "waiting_customer")
    ticket_message(
        conn, siteload_connector, "agent", "Crew already on site", at(11, 10), internal=True
    )
    make(conn, "site", status="planned", grid_capacity_kw=500, city="York")
    report = cross_support.site_status_support_ticket_pressure(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "site_status",
        {
            "active": {
                "sites": 1,
                "sites_with_tickets": 1,
                "tickets": 2,
                "critical_or_high": 1,
                "critical": 1,
                "unresolved": 1,
                "resolved_or_closed": 1,
                "cannot_charge": 1,
                "site_access": 1,
                "categories": 2,
                "customers": 1,
                "charge_points": 1,
                "awaiting_first_response": 0,
                "messages": 2,
                "internal_notes": 0,
                "affected_site_permille": 1000,
                "tickets_per_site_milli": 2000,
            },
            "maintenance": {
                "sites": 1,
                "sites_with_tickets": 1,
                "tickets": 1,
                "critical_or_high": 1,
                "critical": 0,
                "unresolved": 1,
                "connector_fault": 1,
                "awaiting_first_response": 1,
                "messages": 1,
                "internal_notes": 1,
            },
            "planned": {"sites": 1, "tickets": 0, "messages": 0},
            "decommissioned": {"sites": 0, "tickets": 0},
        },
        sites=3,
        tickets=3,
        unresolved=2,
        messages=3,
        hidden=("Whole row offline", "Gate will not open", "Crew already on site"),
    )

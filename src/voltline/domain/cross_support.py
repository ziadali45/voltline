"""Cross-support reports: service queues joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    NOTIFICATION_FAILURE_RATE,
    NOTIFICATION_SENT_RATE,
    SEVERE_FAULT_RATE,
    band_report,
    period_bands,
    period_labels,
)
from voltline.specs_network import SITE_STATUSES
from voltline.specs_operations import FAULT_STATUSES
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.specs_platform import (
    NOTIFICATION_CHANNELS,
    TARGET_STATUSES,
)
from voltline.specs_support import (
    MESSAGE_AUTHOR_KINDS,
    TICKET_PRIORITIES,
    TICKET_STATUSES,
)
from voltline.store import Record


def fault_status_severity_sources(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by status with severity and source split in a period.

    An open critical fault from telemetry and an open minor fault from
    a driver are different queues sharing one status. Status rows
    carry severity and source so triage order is obvious.
    """
    return period_bands(
        conn,
        "SELECT fsf.status AS fault_status, COUNT(*) AS faults, "
        "COALESCE(SUM(fsf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(fsf.severity = 'critical'), 0) AS critical, COALESCE(SUM(fsf.source = "
        "'telemetry'), 0) AS telemetry, COALESCE(SUM(fsf.source = 'customer'), 0) AS "
        "customer, COALESCE(SUM(fsf.source = 'operator'), 0) AS operator, "
        "COALESCE(SUM(fsf.source = 'inspection'), 0) AS inspection, COUNT(DISTINCT "
        "fsf.charge_point_id) AS charge_points, COUNT(DISTINCT fsf.connector_id) AS "
        "connectors FROM faults fsf WHERE fsf.reported_at >= ? AND fsf.reported_at < ? "
        "GROUP BY fault_status ORDER BY faults DESC, fault_status",
        start,
        end,
        rows_key="statuses",
        key="fault_status",
        labels=FAULT_STATUSES,
        totals=("faults", "severe", "telemetry", "customer"),
        ints=(
            "faults",
            "severe",
            "critical",
            "telemetry",
            "customer",
            "operator",
            "inspection",
            "charge_points",
            "connectors",
        ),
        derived=(
            SEVERE_FAULT_RATE,
            ("telemetry_permille", "permille", "telemetry", "faults"),
            ("fault_share_permille", "share", "faults", "faults"),
        ),
    )


def maintenance_technician_status_faults(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Maintenance jobs by technician and status in a period.

    A technician carrying three scheduled severe-fault jobs is
    overloaded in a way job counts hide. Technician rows carry status
    and linked severity so load can be rebalanced before it slips.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(tsj.technician, 'unassigned') AS technician, "
        "COUNT(*) AS jobs, COALESCE(SUM(tsj.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(tsj.status = 'scheduled'), 0) AS scheduled, COALESCE(SUM(tsj.status = "
        "'in_progress'), 0) AS in_progress, COALESCE(SUM(tsj.status = 'cancelled'), 0) AS "
        "cancelled, COALESCE(SUM(tsj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(tsj.actual_cost_cents), 0) AS actual_cents, COALESCE(SUM(tsj.fault_id "
        "IS NOT NULL), 0) AS fault_linked, COALESCE(SUM(tsf.severity IN ('high', "
        "'critical')), 0) AS severe_linked, COUNT(DISTINCT tsj.charge_point_id) AS "
        "charge_points FROM maintenance_jobs tsj LEFT JOIN faults tsf ON tsf.id = "
        "tsj.fault_id WHERE tsj.scheduled_for >= substr(?, 1, 10) AND tsj.scheduled_for < "
        "substr(?, 1, 10) GROUP BY technician ORDER BY jobs DESC, technician",
        start,
        end,
        rows_key="technicians",
        strs=("technician",),
        totals=("jobs", "completed", "estimated_cents", "actual_cents"),
        ints=(
            "jobs",
            "completed",
            "scheduled",
            "in_progress",
            "cancelled",
            "estimated_cents",
            "actual_cents",
            "fault_linked",
            "severe_linked",
            "charge_points",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "jobs"),
            ("fault_linked_permille", "permille", "fault_linked", "jobs"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
    )


def campaign_target_status_versions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign targets by status with version spread in a period.

    Failed targets concentrated on one version indict the release;
    spread across versions they indict the estate. Target status rows
    carry version and campaign spread to tell the two apart.
    """
    return period_bands(
        conn,
        "SELECT tst.status AS target_status, COUNT(*) AS targets, "
        "COUNT(DISTINCT tst.campaign_id) AS campaigns, COUNT(DISTINCT tsc.target_version) "
        "AS versions, COUNT(DISTINCT tst.charge_point_id) AS charge_points, COUNT(DISTINCT "
        "CASE WHEN tsc.status = 'draft' THEN tsc.id END) AS draft_campaigns, COUNT(DISTINCT "
        "CASE WHEN tsc.status = 'rolling' THEN tsc.id END) AS rolling_campaigns FROM "
        "campaign_targets tst JOIN firmware_campaigns tsc ON tsc.id = tst.campaign_id WHERE "
        "tsc.scheduled_for >= substr(?, 1, 10) AND tsc.scheduled_for < substr(?, 1, 10) "
        "GROUP BY target_status ORDER BY targets DESC, target_status",
        start,
        end,
        rows_key="statuses",
        key="target_status",
        labels=TARGET_STATUSES,
        totals=("targets", "campaigns", "versions"),
        ints=(
            "targets",
            "campaigns",
            "versions",
            "charge_points",
            "draft_campaigns",
            "rolling_campaigns",
        ),
        derived=(
            ("target_share_permille", "share", "targets", "targets"),
            ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns"),
            ("targets_per_version_milli", "avg_milli", "targets", "versions"),
        ),
    )


def notification_channel_status_customers(conn: sqlite3.Connection) -> Record:
    """Notifications by channel with status and owner split.

    Email failure is a provider problem; SMS failure to suspended
    accounts is a dunning problem. Channel rows carry status and owner
    splits so each failure lands with its owner.
    """
    return band_report(
        conn,
        "SELECT chn.channel AS channel, COUNT(*) AS notifications, "
        "COALESCE(SUM(chn.status = 'sent'), 0) AS sent, COALESCE(SUM(chn.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(chn.status = 'queued'), 0) AS queued, "
        "COUNT(DISTINCT chn.customer_id) AS customers, COUNT(DISTINCT chn.template) AS "
        "templates, COUNT(DISTINCT CASE WHEN chc.status = 'active' THEN chc.id END) AS "
        "active_customers, COUNT(DISTINCT CASE WHEN chc.status = 'suspended' THEN chc.id "
        "END) AS suspended_customers FROM notifications chn JOIN customers chc ON chc.id = "
        "chn.customer_id GROUP BY channel ORDER BY notifications DESC, channel",
        rows_key="channels",
        key="channel",
        labels=NOTIFICATION_CHANNELS,
        totals=("notifications", "sent", "failed", "queued"),
        ints=(
            "notifications",
            "sent",
            "failed",
            "queued",
            "customers",
            "templates",
            "active_customers",
            "suspended_customers",
        ),
        derived=(
            NOTIFICATION_SENT_RATE,
            NOTIFICATION_FAILURE_RATE,
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
        ),
    )


def customer_status_api_key_scopes(conn: sqlite3.Connection) -> Record:
    """Api keys by owner status with scope split.

    Keys held by suspended or closed accounts are standing access
    nobody reviews. Owner-status rows carry scope and expiry splits so
    the widest standing access is named first.
    """
    return band_report(
        conn,
        "SELECT ckc.status AS customer_status, COUNT(DISTINCT ckc.id) "
        "AS customers, COUNT(cka.id) AS keys, COALESCE(SUM(cka.status = 'active'), 0) AS "
        "active_keys, COALESCE(SUM(cka.status = 'revoked'), 0) AS revoked_keys, "
        "COALESCE(SUM(cka.status = 'expired'), 0) AS expired_keys, COALESCE(SUM(cka.scopes "
        "LIKE '%admin%'), 0) AS admin_keys, COALESCE(SUM(cka.scopes LIKE '%write%'), 0) AS "
        "write_keys, COALESCE(SUM(cka.expires_at IS NOT NULL), 0) AS expiring_keys, "
        "COALESCE(SUM(cka.last_used_at IS NULL), 0) AS never_used FROM customers ckc LEFT "
        "JOIN api_keys cka ON cka.customer_id = ckc.id GROUP BY customer_status ORDER BY "
        "customers DESC, customer_status",
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        totals=("customers", "keys", "admin_keys", "never_used"),
        ints=(
            "customers",
            "keys",
            "active_keys",
            "revoked_keys",
            "expired_keys",
            "admin_keys",
            "write_keys",
            "expiring_keys",
            "never_used",
        ),
        derived=(
            ("keys_per_customer_milli", "avg_milli", "keys", "customers"),
            ("admin_permille", "permille", "admin_keys", "keys"),
            ("never_used_permille", "permille", "never_used", "keys"),
        ),
    )


def load_event_site_status_reason(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by site status with reason split in a period.

    Curtailment at an active site costs charging; at a maintenance
    site it is free, and the reason says who asked. Site-status rows
    carry the reason split beside cap totals.
    """
    return period_bands(
        conn,
        "SELECT lss.status AS site_status, COUNT(DISTINCT lss.id) AS "
        "sites, COUNT(lse.id) AS events, COALESCE(SUM(lse.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(lse.status = 'active'), 0) AS active_events, "
        "COALESCE(SUM(lse.status = 'scheduled'), 0) AS scheduled, COALESCE(SUM(lse.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(lse.cap_kw), 0) AS cap_kw_total, "
        "COALESCE(SUM(lse.reason = 'emergency'), 0) AS emergency_events, "
        "COALESCE(SUM(lse.reason = 'peak_shaving'), 0) AS peak_shaving_events, "
        "COALESCE(SUM(lse.reason = 'grid_signal'), 0) AS grid_signal_events FROM sites lss "
        "LEFT JOIN load_events lse ON lse.site_id = lss.id AND lse.starts_at >= ? AND "
        "lse.starts_at < ? GROUP BY site_status ORDER BY sites DESC, site_status",
        start,
        end,
        rows_key="statuses",
        key="site_status",
        labels=SITE_STATUSES,
        totals=("sites", "events", "cap_kw_total"),
        ints=(
            "sites",
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cancelled",
            "cap_kw_total",
            "emergency_events",
            "peak_shaving_events",
            "grid_signal_events",
        ),
        derived=(
            ("events_per_site_milli", "avg_milli", "events", "sites"),
            ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
            ("completion_permille", "permille", "completed", "events"),
        ),
    )


def ticket_priority_status_message_load(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Support tickets by priority, with outcome and thread load.

    Critical tickets still awaiting a public reply are the breach
    queue; resolved-late tickets show where the SLA clock was lost.
    Priority rows carry status, response, lateness and message
    authorship so urgency is judged by handling, not labels alone.
    """
    return period_bands(
        conn,
        "SELECT prt.priority AS ticket_priority, "
        "COUNT(DISTINCT prt.id) AS tickets, COUNT(DISTINCT CASE WHEN prt.status IN "
        "('open', 'triaged', 'in_progress', 'waiting_customer') THEN prt.id END) AS "
        "unresolved, COUNT(DISTINCT CASE WHEN prt.status IN ('resolved', 'closed') THEN "
        "prt.id END) AS resolved_or_closed, COUNT(DISTINCT CASE WHEN prt.status IN "
        "('open', 'triaged', 'in_progress', 'waiting_customer') AND "
        "prt.first_response_at IS NULL THEN prt.id END) AS awaiting_first_response, "
        "COUNT(DISTINCT CASE WHEN prt.first_response_at IS NOT NULL THEN prt.id END) AS "
        "responded, COUNT(DISTINCT CASE WHEN prt.resolved_at IS NOT NULL AND "
        "prt.resolved_at > prt.sla_due_at THEN prt.id END) AS resolved_late, "
        "COUNT(DISTINCT CASE WHEN prt.resolved_at IS NOT NULL AND prt.resolved_at <= "
        "prt.sla_due_at THEN prt.id END) AS resolved_on_time, COUNT(DISTINCT "
        "prt.category) AS categories, COUNT(DISTINCT prt.customer_id) AS customers, "
        "COUNT(DISTINCT prt.site_id) AS sites, COUNT(DISTINCT prt.charge_point_id) AS "
        "charge_points, COUNT(DISTINCT prt.assignee) AS assignees, COUNT(DISTINCT "
        "prm.id) AS messages, COUNT(DISTINCT CASE WHEN prm.author_kind = 'customer' "
        "THEN prm.id END) AS customer_messages, COUNT(DISTINCT CASE WHEN "
        "prm.author_kind = 'agent' AND prm.internal = 0 THEN prm.id END) AS "
        "agent_replies, COUNT(DISTINCT CASE WHEN prm.internal = 1 THEN prm.id END) AS "
        "internal_notes FROM support_tickets prt LEFT JOIN ticket_messages prm ON "
        "prm.support_ticket_id = prt.id WHERE prt.opened_at >= ? AND prt.opened_at < ? "
        "GROUP BY ticket_priority ORDER BY tickets DESC, ticket_priority",
        start,
        end,
        rows_key="priorities",
        key="ticket_priority",
        labels=TICKET_PRIORITIES,
        totals=("tickets", "unresolved", "awaiting_first_response", "messages"),
        ints=(
            "tickets",
            "unresolved",
            "resolved_or_closed",
            "awaiting_first_response",
            "responded",
            "resolved_late",
            "resolved_on_time",
            "categories",
            "customers",
            "sites",
            "charge_points",
            "assignees",
            "messages",
            "customer_messages",
            "agent_replies",
            "internal_notes",
        ),
        derived=(
            ("ticket_share_permille", "share", "tickets", "tickets"),
            ("unresolved_permille", "permille", "unresolved", "tickets"),
            ("awaiting_response_permille", "permille", "awaiting_first_response", "tickets"),
            ("messages_per_ticket_milli", "avg_milli", "messages", "tickets"),
        ),
    )


def ticket_assignee_category_message_load(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Support tickets by assignee, with category and thread load.

    One responder carrying every critical cannot-charge case is a
    rota risk even when total counts look even. Assignee rows carry
    urgency, category, outcome and internal-note load, with the
    unassigned queue named rather than hidden.
    """
    return period_labels(
        conn,
        "SELECT CASE WHEN ast.assignee IS NULL OR "
        "ast.assignee = '' THEN 'unassigned' ELSE ast.assignee END AS assignee, "
        "COUNT(DISTINCT ast.id) AS tickets, COUNT(DISTINCT CASE WHEN ast.priority IN "
        "('critical', 'high') THEN ast.id END) AS critical_or_high, COUNT(DISTINCT CASE "
        "WHEN ast.priority = 'critical' THEN ast.id END) AS critical, COUNT(DISTINCT "
        "CASE WHEN ast.status IN ('open', 'triaged', 'in_progress', "
        "'waiting_customer') THEN ast.id END) AS unresolved, COUNT(DISTINCT CASE WHEN "
        "ast.status IN ('resolved', 'closed') THEN ast.id END) AS resolved_or_closed, "
        "COUNT(DISTINCT CASE WHEN ast.category = 'cannot_charge' THEN ast.id END) AS "
        "cannot_charge, COUNT(DISTINCT CASE WHEN ast.category = 'payment' THEN ast.id "
        "END) AS payment, COUNT(DISTINCT CASE WHEN ast.category = 'connector_fault' "
        "THEN ast.id END) AS connector_fault, COUNT(DISTINCT ast.category) AS "
        "categories, COUNT(DISTINCT ast.customer_id) AS customers, COUNT(DISTINCT "
        "ast.site_id) AS sites, COUNT(DISTINCT asm.id) AS messages, COUNT(DISTINCT CASE "
        "WHEN asm.internal = 1 THEN asm.id END) AS internal_notes, COUNT(DISTINCT CASE "
        "WHEN asm.author_kind = 'customer' THEN asm.id END) AS customer_messages FROM "
        "support_tickets ast LEFT JOIN ticket_messages asm ON asm.support_ticket_id = "
        "ast.id WHERE ast.opened_at >= ? AND ast.opened_at < ? GROUP BY assignee ORDER "
        "BY tickets DESC, assignee",
        start,
        end,
        rows_key="assignees",
        strs=("assignee",),
        totals=("tickets", "unresolved", "critical_or_high", "messages"),
        ints=(
            "tickets",
            "critical_or_high",
            "critical",
            "unresolved",
            "resolved_or_closed",
            "cannot_charge",
            "payment",
            "connector_fault",
            "categories",
            "customers",
            "sites",
            "messages",
            "internal_notes",
            "customer_messages",
        ),
        derived=(
            ("unresolved_permille", "permille", "unresolved", "tickets"),
            ("critical_or_high_permille", "permille", "critical_or_high", "tickets"),
            ("messages_per_ticket_milli", "avg_milli", "messages", "tickets"),
        ),
    )


def ticket_status_linkage_message_load(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Support tickets by status, with record linkage and threads.

    A waiting ticket with no customer link cannot be chased, and an
    in-progress case with no charge point cannot be dispatched.
    Status rows carry which records each queue is attached to, how
    urgent it is, and whether anyone has publicly replied.
    """
    return period_bands(
        conn,
        "SELECT stt.status AS ticket_status, "
        "COUNT(DISTINCT stt.id) AS tickets, COUNT(DISTINCT CASE WHEN stt.priority = "
        "'critical' THEN stt.id END) AS critical, COUNT(DISTINCT CASE WHEN "
        "stt.priority = 'high' THEN stt.id END) AS high, COUNT(DISTINCT CASE WHEN "
        "stt.customer_id IS NOT NULL THEN stt.id END) AS customer_linked, "
        "COUNT(DISTINCT CASE WHEN stt.site_id IS NOT NULL THEN stt.id END) AS "
        "site_linked, COUNT(DISTINCT CASE WHEN stt.charge_point_id IS NOT NULL THEN "
        "stt.id END) AS charge_point_linked, COUNT(DISTINCT CASE WHEN stt.customer_id "
        "IS NOT NULL AND stt.site_id IS NOT NULL AND stt.charge_point_id IS NOT NULL "
        "THEN stt.id END) AS fully_linked, COUNT(DISTINCT CASE WHEN stt.customer_id IS "
        "NULL THEN stt.id END) AS no_customer, COUNT(DISTINCT stt.category) AS "
        "categories, COUNT(DISTINCT stt.customer_id) AS customers, COUNT(DISTINCT "
        "stt.site_id) AS sites, COUNT(DISTINCT stt.charge_point_id) AS charge_points, "
        "COUNT(DISTINCT stt.assignee) AS assignees, COUNT(DISTINCT CASE WHEN "
        "stt.first_response_at IS NULL THEN stt.id END) AS without_first_response, "
        "COUNT(DISTINCT CASE WHEN stt.first_response_at IS NOT NULL THEN stt.id END) AS "
        "responded, COUNT(DISTINCT stm.id) AS messages, COUNT(DISTINCT CASE WHEN "
        "stm.author_kind = 'customer' THEN stm.id END) AS customer_messages, "
        "COUNT(DISTINCT CASE WHEN stm.internal = 1 THEN stm.id END) AS internal_notes "
        "FROM support_tickets stt LEFT JOIN ticket_messages stm ON "
        "stm.support_ticket_id = stt.id WHERE stt.opened_at >= ? AND stt.opened_at < ? "
        "GROUP BY ticket_status ORDER BY tickets DESC, ticket_status",
        start,
        end,
        rows_key="statuses",
        key="ticket_status",
        labels=TICKET_STATUSES,
        totals=("tickets", "fully_linked", "without_first_response", "messages"),
        ints=(
            "tickets",
            "critical",
            "high",
            "customer_linked",
            "site_linked",
            "charge_point_linked",
            "fully_linked",
            "no_customer",
            "categories",
            "customers",
            "sites",
            "charge_points",
            "assignees",
            "without_first_response",
            "responded",
            "messages",
            "customer_messages",
            "internal_notes",
        ),
        derived=(
            ("ticket_share_permille", "share", "tickets", "tickets"),
            ("customer_linked_permille", "permille", "customer_linked", "tickets"),
            ("without_response_permille", "permille", "without_first_response", "tickets"),
            ("messages_per_ticket_milli", "avg_milli", "messages", "tickets"),
        ),
    )


def ticket_message_author_ticket_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Ticket messages by author kind, judged by their tickets.

    Agent volume that is mostly internal notes is not customer
    contact, and system messages on resolved tickets are closure
    traffic. Author rows carry ticket urgency, category and outcome
    so thread activity is not mistaken for progress.
    """
    return period_bands(
        conn,
        "SELECT aum.author_kind AS author_kind, COUNT(*) AS "
        "messages, COUNT(DISTINCT aum.support_ticket_id) AS tickets, COALESCE(SUM("
        "aum.internal = 1), 0) AS internal_notes, COALESCE(SUM(aum.internal = 0), 0) "
        "AS public_messages, COUNT(DISTINCT aut.category) AS categories, "
        "COALESCE(SUM(aut.category = 'cannot_charge'), 0) AS cannot_charge_messages, "
        "COALESCE(SUM(aut.category = 'payment'), 0) AS payment_messages, "
        "COALESCE(SUM(aut.category = 'connector_fault'), 0) AS "
        "connector_fault_messages, COALESCE(SUM(aut.priority = 'critical'), 0) AS "
        "critical_ticket_messages, COALESCE(SUM(aut.priority = 'high'), 0) AS "
        "high_ticket_messages, COALESCE(SUM(aut.status IN ('open', 'triaged', "
        "'in_progress', 'waiting_customer')), 0) AS unresolved_ticket_messages, "
        "COALESCE(SUM(aut.status IN ('resolved', 'closed')), 0) AS "
        "resolved_ticket_messages, COUNT(DISTINCT aut.customer_id) AS customers, "
        "COUNT(DISTINCT aut.site_id) AS sites, COUNT(DISTINCT aut.charge_point_id) AS "
        "charge_points, COUNT(DISTINCT aut.assignee) AS assignees FROM ticket_messages "
        "aum JOIN support_tickets aut ON aut.id = aum.support_ticket_id WHERE "
        "aum.sent_at >= ? AND aum.sent_at < ? GROUP BY author_kind ORDER BY messages "
        "DESC, author_kind",
        start,
        end,
        rows_key="authors",
        key="author_kind",
        labels=MESSAGE_AUTHOR_KINDS,
        totals=("messages", "internal_notes", "unresolved_ticket_messages"),
        ints=(
            "messages",
            "tickets",
            "internal_notes",
            "public_messages",
            "categories",
            "cannot_charge_messages",
            "payment_messages",
            "connector_fault_messages",
            "critical_ticket_messages",
            "high_ticket_messages",
            "unresolved_ticket_messages",
            "resolved_ticket_messages",
            "customers",
            "sites",
            "charge_points",
            "assignees",
        ),
        derived=(
            ("message_share_permille", "share", "messages", "messages"),
            ("internal_permille", "permille", "internal_notes", "messages"),
            ("unresolved_permille", "permille", "unresolved_ticket_messages", "messages"),
            ("messages_per_ticket_milli", "avg_milli", "messages", "tickets"),
        ),
    )


def customer_status_support_ticket_load(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Support tickets by customer status in a period.

    Tickets from suspended accounts may be the reason for the
    suspension or a reason to lift it; tickets from closed accounts
    should not exist unexamined. Customer-status rows carry ticket
    urgency, category, response and thread load beside the base.
    """
    return period_bands(
        conn,
        "SELECT cuc.status AS customer_status, "
        "COUNT(DISTINCT cuc.id) AS customers, COUNT(DISTINCT cut.customer_id) AS "
        "customers_with_tickets, COUNT(DISTINCT cut.id) AS tickets, COUNT(DISTINCT CASE "
        "WHEN cut.priority IN ('critical', 'high') THEN cut.id END) AS critical_or_high, "
        "COUNT(DISTINCT CASE WHEN cut.status IN ('open', 'triaged', 'in_progress', "
        "'waiting_customer') THEN cut.id END) AS unresolved, COUNT(DISTINCT CASE WHEN "
        "cut.status IN ('resolved', 'closed') THEN cut.id END) AS resolved_or_closed, "
        "COUNT(DISTINCT CASE WHEN cut.category = 'cannot_charge' THEN cut.id END) AS "
        "cannot_charge, COUNT(DISTINCT CASE WHEN cut.category = 'payment' THEN cut.id "
        "END) AS payment, COUNT(DISTINCT CASE WHEN cut.category = 'account' THEN cut.id "
        "END) AS account, COUNT(DISTINCT cut.category) AS categories, COUNT(DISTINCT "
        "cut.site_id) AS sites, COUNT(DISTINCT cut.charge_point_id) AS charge_points, "
        "COUNT(DISTINCT cut.assignee) AS assignees, COUNT(DISTINCT CASE WHEN cut.status "
        "IN ('open', 'triaged', 'in_progress', 'waiting_customer') AND "
        "cut.first_response_at IS NULL THEN cut.id END) AS awaiting_first_response, "
        "COUNT(DISTINCT cum.id) AS messages, COUNT(DISTINCT CASE WHEN cum.internal = 1 "
        "THEN cum.id END) AS internal_notes FROM customers cuc LEFT JOIN "
        "support_tickets cut ON cut.customer_id = cuc.id AND cut.opened_at >= ? AND "
        "cut.opened_at < ? LEFT JOIN ticket_messages cum ON cum.support_ticket_id = "
        "cut.id GROUP BY customer_status ORDER BY customers DESC, customer_status",
        start,
        end,
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        totals=("customers", "tickets", "unresolved", "messages"),
        ints=(
            "customers",
            "customers_with_tickets",
            "tickets",
            "critical_or_high",
            "unresolved",
            "resolved_or_closed",
            "cannot_charge",
            "payment",
            "account",
            "categories",
            "sites",
            "charge_points",
            "assignees",
            "awaiting_first_response",
            "messages",
            "internal_notes",
        ),
        derived=(
            ("tickets_per_customer_milli", "avg_milli", "tickets", "customers"),
            ("affected_customer_permille", "permille", "customers_with_tickets", "customers"),
            ("unresolved_permille", "permille", "unresolved", "tickets"),
            ("messages_per_ticket_milli", "avg_milli", "messages", "tickets"),
        ),
    )


def site_status_support_ticket_pressure(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Support tickets by site status in a period.

    Cannot-charge tickets at an active site are lost charging now;
    the same tickets at a maintenance site may already have a crew
    booked. Site-status rows carry ticket urgency, category and
    thread load beside the estate base they pressure.
    """
    return period_bands(
        conn,
        "SELECT sis.status AS site_status, COUNT(DISTINCT "
        "sis.id) AS sites, COUNT(DISTINCT sit.site_id) AS sites_with_tickets, "
        "COUNT(DISTINCT sit.id) AS tickets, COUNT(DISTINCT CASE WHEN sit.priority IN "
        "('critical', 'high') THEN sit.id END) AS critical_or_high, COUNT(DISTINCT CASE "
        "WHEN sit.priority = 'critical' THEN sit.id END) AS critical, COUNT(DISTINCT "
        "CASE WHEN sit.status IN ('open', 'triaged', 'in_progress', "
        "'waiting_customer') THEN sit.id END) AS unresolved, COUNT(DISTINCT CASE WHEN "
        "sit.status IN ('resolved', 'closed') THEN sit.id END) AS resolved_or_closed, "
        "COUNT(DISTINCT CASE WHEN sit.category = 'cannot_charge' THEN sit.id END) AS "
        "cannot_charge, COUNT(DISTINCT CASE WHEN sit.category = 'site_access' THEN "
        "sit.id END) AS site_access, COUNT(DISTINCT CASE WHEN sit.category = "
        "'connector_fault' THEN sit.id END) AS connector_fault, COUNT(DISTINCT "
        "sit.category) AS categories, COUNT(DISTINCT sit.customer_id) AS customers, "
        "COUNT(DISTINCT sit.charge_point_id) AS charge_points, COUNT(DISTINCT "
        "sit.assignee) AS assignees, COUNT(DISTINCT CASE WHEN sit.status IN ('open', "
        "'triaged', 'in_progress', 'waiting_customer') AND sit.first_response_at IS "
        "NULL THEN sit.id END) AS awaiting_first_response, COUNT(DISTINCT sim.id) AS "
        "messages, COUNT(DISTINCT CASE WHEN sim.internal = 1 THEN sim.id END) AS "
        "internal_notes FROM sites sis LEFT JOIN support_tickets sit ON sit.site_id = "
        "sis.id AND sit.opened_at >= ? AND sit.opened_at < ? LEFT JOIN ticket_messages "
        "sim ON sim.support_ticket_id = sit.id GROUP BY site_status ORDER BY sites DESC, "
        "site_status",
        start,
        end,
        rows_key="statuses",
        key="site_status",
        labels=SITE_STATUSES,
        totals=("sites", "tickets", "unresolved", "messages"),
        ints=(
            "sites",
            "sites_with_tickets",
            "tickets",
            "critical_or_high",
            "critical",
            "unresolved",
            "resolved_or_closed",
            "cannot_charge",
            "site_access",
            "connector_fault",
            "categories",
            "customers",
            "charge_points",
            "assignees",
            "awaiting_first_response",
            "messages",
            "internal_notes",
        ),
        derived=(
            ("tickets_per_site_milli", "avg_milli", "tickets", "sites"),
            ("affected_site_permille", "permille", "sites_with_tickets", "sites"),
            ("unresolved_permille", "permille", "unresolved", "tickets"),
            ("messages_per_ticket_milli", "avg_milli", "messages", "tickets"),
        ),
    )

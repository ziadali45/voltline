"""Notification analysis: channels, templates, pressure and retries.

Read models over queued, sent and failed customer messages.
Payload summaries are counted for presence only and never selected,
so message content cannot leak through an operations report.
Failure rates divide by decided messages (sent plus failed);
queued work is reported beside the rate, never inside it.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, permille_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record


def channel_mix(conn: sqlite3.Connection) -> Record:
    """Delivery outcomes by channel, empty channels included.

    Email, sms and push always appear so a channel nobody uses is
    visible next to one that is failing. Payload presence counts
    messages carrying a summary; the summary itself stays unread.
    """
    channel_source = conn.execute(
        "SELECT cm.channel AS channel, COUNT(*) AS notifications,"
        " COALESCE(SUM(cm.status = 'queued'), 0) AS queued_messages,"
        " COALESCE(SUM(cm.status = 'sent'), 0) AS sent_messages,"
        " COALESCE(SUM(cm.status = 'failed'), 0) AS failed_messages,"
        " COUNT(DISTINCT cm.customer_id) AS customers,"
        " COUNT(DISTINCT cm.template) AS templates,"
        " COALESCE(SUM(cm.payload_summary IS NOT NULL), 0) AS payload_present"
        " FROM notifications cm GROUP BY cm.channel ORDER BY cm.channel").fetchall()
    channel_found = {str(r["channel"]): r for r in channel_source}
    channel_mix_rows: list[Record] = []
    for channel_label in ("email", "sms", "push"):
        channel_row = channel_found.get(channel_label)
        if channel_row is None:
            channel_mix_rows.append({
                "channel": channel_label, "notifications": 0, "queued_messages": 0,
                "sent_messages": 0, "failed_messages": 0, "customers": 0,
                "templates": 0, "payload_present": 0, "decided_messages": 0,
                "failure_permille": 0, "sent_permille": 0, "queued_permille": 0})
        else:
            channel_entry = typed_row(
                channel_row, ints=("notifications", "queued_messages", "sent_messages",
                                   "failed_messages", "customers", "templates",
                                   "payload_present"),
                strs=("channel",))
            decided_channel = (as_int(channel_entry, "sent_messages")
                               + as_int(channel_entry, "failed_messages"))
            channel_entry["decided_messages"] = decided_channel
            channel_entry["failure_permille"] = permille_of(
                as_int(channel_entry, "failed_messages"), decided_channel)
            channel_notifications = as_int(channel_entry, "notifications")
            channel_entry["sent_permille"] = permille_of(
                as_int(channel_entry, "sent_messages"), channel_notifications)
            channel_entry["queued_permille"] = permille_of(
                as_int(channel_entry, "queued_messages"), channel_notifications)
            channel_mix_rows.append(channel_entry)
    total_channel_messages = sum(as_int(r, "notifications") for r in channel_mix_rows)
    return {
        "channels": channel_mix_rows, "notifications": total_channel_messages,
        "queued_messages": sum(as_int(r, "queued_messages") for r in channel_mix_rows),
        "sent_messages": sum(as_int(r, "sent_messages") for r in channel_mix_rows),
        "failed_messages": sum(as_int(r, "failed_messages") for r in channel_mix_rows),
        "payload_present": sum(as_int(r, "payload_present") for r in channel_mix_rows),
        "active_channels": sum(1 for r in channel_mix_rows
                               if as_int(r, "notifications") > 0),
    }


def template_outcomes(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Templates ranked by failures, then volume.

    Share is permille of every notification, not only the listed
    templates, so truncation cannot inflate a template's weight.
    Channel spread shows whether a failing template is confined to
    one delivery route or broken everywhere it is used.
    """
    validate_limit(limit, maximum=331)
    template_source = conn.execute(
        "SELECT tm.template AS template, COUNT(*) AS notifications,"
        " COALESCE(SUM(tm.status = 'queued'), 0) AS queued_messages,"
        " COALESCE(SUM(tm.status = 'sent'), 0) AS sent_messages,"
        " COALESCE(SUM(tm.status = 'failed'), 0) AS failed_messages,"
        " COUNT(DISTINCT tm.customer_id) AS customers,"
        " COUNT(DISTINCT tm.channel) AS channels,"
        " COALESCE(SUM(tm.payload_summary IS NOT NULL), 0) AS payload_present,"
        " COALESCE(SUM(tm.payload_summary IS NULL"
        " AND tm.status = 'queued'), 0) AS queued_without_payload"
        " FROM notifications tm GROUP BY tm.template"
        " ORDER BY failed_messages DESC, notifications DESC, tm.template").fetchall()
    template_total = sum(int(r["notifications"]) for r in template_source)
    template_outcome_rows: list[Record] = []
    for template_row in template_source[:limit]:
        template_entry = typed_row(
            template_row, ints=("notifications", "queued_messages", "sent_messages",
                                "failed_messages", "customers", "channels",
                                "payload_present", "queued_without_payload"),
            strs=("template",))
        decided_template = (as_int(template_entry, "sent_messages")
                            + as_int(template_entry, "failed_messages"))
        template_entry["decided_messages"] = decided_template
        template_entry["failure_permille"] = permille_of(
            as_int(template_entry, "failed_messages"), decided_template)
        template_notifications = as_int(template_entry, "notifications")
        template_entry["share_permille"] = permille_of(template_notifications, template_total)
        template_entry["payload_permille"] = permille_of(
            as_int(template_entry, "payload_present"), template_notifications)
        template_outcome_rows.append(template_entry)
    return {
        "templates": template_outcome_rows, "template_total": len(template_source),
        "truncated": len(template_source) > limit, "limit": limit,
        "notifications": template_total,
        "failed_messages": sum(as_int(r, "failed_messages")
                               for r in template_outcome_rows),
        "queued_without_payload": sum(as_int(item, "queued_without_payload")
                                      for item in template_outcome_rows),
    }


def customer_pressure(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Message pressure per customer, silent customers included.

    Ranking is queued first, then failed, then volume: a customer
    waiting on messages needs attention before one whose messages
    merely failed in the past. Zero-message customers stay listed
    so coverage gaps are not mistaken for calm.
    """
    validate_limit(limit, maximum=337)
    pressure_source = conn.execute(
        "SELECT pc.id AS customer_id, pc.name AS customer_name,"
        " pc.status AS customer_status, COUNT(pn.id) AS notifications,"
        " COALESCE(SUM(pn.status = 'queued'), 0) AS queued_messages,"
        " COALESCE(SUM(pn.status = 'sent'), 0) AS sent_messages,"
        " COALESCE(SUM(pn.status = 'failed'), 0) AS failed_messages,"
        " COUNT(DISTINCT pn.channel) AS channels,"
        " COUNT(DISTINCT pn.template) AS templates,"
        " COALESCE(SUM(pn.payload_summary IS NOT NULL), 0) AS payload_present"
        " FROM customers pc"
        " LEFT JOIN notifications pn ON pn.customer_id = pc.id"
        " GROUP BY pc.id, pc.name, pc.status"
        " ORDER BY queued_messages DESC, failed_messages DESC,"
        " notifications DESC, pc.id").fetchall()
    pressure_rows: list[Record] = []
    for pressure_row in pressure_source[:limit]:
        pressure_entry = typed_row(
            pressure_row, ints=("customer_id", "notifications", "queued_messages",
                                "sent_messages", "failed_messages", "channels",
                                "templates", "payload_present"),
            strs=("customer_status", "customer_name"))
        decided_pressure = (as_int(pressure_entry, "sent_messages")
                            + as_int(pressure_entry, "failed_messages"))
        pressure_entry["decided_messages"] = decided_pressure
        pressure_entry["failure_permille"] = permille_of(
            as_int(pressure_entry, "failed_messages"), decided_pressure)
        pressure_entry["queued_permille"] = permille_of(
            as_int(pressure_entry, "queued_messages"),
            as_int(pressure_entry, "notifications"))
        pressure_channels = as_int(pressure_entry, "channels")
        pressure_entry["messages_per_channel_milli"] = (
            average_milli(as_int(pressure_entry, "notifications"), pressure_channels)
            if pressure_channels else 0)
        pressure_rows.append(pressure_entry)
    return {
        "customers": pressure_rows, "customer_total": len(pressure_source),
        "truncated": len(pressure_source) > limit, "limit": limit,
        "notifications": sum(as_int(r, "notifications") for r in pressure_rows),
        "queued_messages": sum(as_int(item, "queued_messages") for item in pressure_rows),
        "silent_customers": sum(1 for r in pressure_rows
                                if as_int(r, "notifications") == 0),
    }


def retry_candidates(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Failed delivery groups worth retrying, by customer and channel.

    Priority weights each failure at 1000 and each already-queued
    message on the same route at 250, so a route with work waiting
    ranks below an equally failed route with nothing in flight.
    Templates are counted, payloads are never read.
    """
    validate_limit(limit, maximum=347)
    retry_source = conn.execute(
        "SELECT rc.id AS customer_id, rc.name AS customer_name,"
        " rc.status AS customer_status, rn.channel AS channel,"
        " COUNT(*) AS failed_messages,"
        " COUNT(DISTINCT rn.template) AS failed_templates,"
        " COALESCE(SUM(rn.payload_summary IS NOT NULL), 0) AS payload_present,"
        " MAX(rn.id) AS latest_failed_id"
        " FROM notifications rn JOIN customers rc ON rc.id = rn.customer_id"
        " WHERE rn.status = 'failed'"
        " GROUP BY rc.id, rc.name, rc.status, rn.channel"
        " ORDER BY failed_messages DESC, rc.id, rn.channel").fetchall()
    queued_source = conn.execute(
        "SELECT customer_id AS queued_customer_id, channel AS queued_channel,"
        " COUNT(*) AS queued_messages FROM notifications"
        " WHERE status = 'queued' GROUP BY customer_id, channel").fetchall()
    queued_by_route = {(int(r["queued_customer_id"]), str(r["queued_channel"])):
                       int(r["queued_messages"]) for r in queued_source}
    retry_rows: list[Record] = []
    for retry_row in retry_source:
        retry_entry = typed_row(
            retry_row, ints=("customer_id", "failed_messages", "failed_templates",
                             "payload_present", "latest_failed_id"),
            strs=("customer_name", "customer_status", "channel"))
        route_queued = queued_by_route.get(
            (as_int(retry_entry, "customer_id"), str(retry_entry["channel"])), 0)
        retry_entry["queued_on_route"] = route_queued
        retry_entry["retry_priority"] = (
            as_int(retry_entry, "failed_messages") * 1000 + route_queued * 250)
        retry_entry["payload_permille"] = permille_of(
            as_int(retry_entry, "payload_present"),
            as_int(retry_entry, "failed_messages"))
        retry_rows.append(retry_entry)
    retry_rows.sort(key=lambda item: (-as_int(item, "retry_priority"),
                                      as_int(item, "customer_id"),
                                      str(item["channel"])))
    return {
        "retry_groups": retry_rows[:limit], "group_total": len(retry_rows),
        "truncated": len(retry_rows) > limit, "limit": limit,
        "failed_messages": sum(as_int(r, "failed_messages") for r in retry_rows),
        "queued_on_failed_routes": sum(as_int(r, "queued_on_route") for r in retry_rows),
        "customers_affected": len({as_int(r, "customer_id") for r in retry_rows}),
    }


def payload_coverage(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Payload-summary coverage by template and channel.

    A queued message without a summary gives operators nothing to
    quote when a customer asks what was sent, so missing queued
    summaries rank first. Presence is counted in SQL; summary text
    is never selected into the report.
    """
    validate_limit(limit, maximum=349)
    coverage_source = conn.execute(
        "SELECT vc.template AS template, vc.channel AS channel,"
        " COUNT(*) AS notifications,"
        " COALESCE(SUM(vc.payload_summary IS NOT NULL), 0) AS payload_present,"
        " COALESCE(SUM(vc.payload_summary IS NULL), 0) AS payload_missing,"
        " COALESCE(SUM(vc.payload_summary IS NULL"
        " AND vc.status = 'queued'), 0) AS queued_missing,"
        " COALESCE(SUM(vc.status = 'queued'), 0) AS queued_messages,"
        " COALESCE(SUM(vc.status = 'sent'), 0) AS sent_messages,"
        " COALESCE(SUM(vc.status = 'failed'), 0) AS failed_messages,"
        " COUNT(DISTINCT vc.customer_id) AS customers"
        " FROM notifications vc GROUP BY vc.template, vc.channel"
        " ORDER BY queued_missing DESC, payload_missing DESC,"
        " notifications DESC, vc.template, vc.channel").fetchall()
    coverage_rows: list[Record] = []
    for coverage_row in coverage_source[:limit]:
        coverage_entry = typed_row(
            coverage_row, ints=("notifications", "payload_present", "payload_missing",
                                "queued_missing", "queued_messages", "sent_messages",
                                "failed_messages", "customers"),
            strs=("template", "channel"))
        coverage_entry["coverage_permille"] = permille_of(
            as_int(coverage_entry, "payload_present"),
            as_int(coverage_entry, "notifications"))
        coverage_entry["queued_missing_permille"] = permille_of(
            as_int(coverage_entry, "queued_missing"),
            as_int(coverage_entry, "queued_messages"))
        decided_coverage = (as_int(coverage_entry, "sent_messages")
                            + as_int(coverage_entry, "failed_messages"))
        coverage_entry["failure_permille"] = permille_of(
            as_int(coverage_entry, "failed_messages"), decided_coverage)
        coverage_rows.append(coverage_entry)
    return {
        "template_channels": coverage_rows, "group_total": len(coverage_source),
        "truncated": len(coverage_source) > limit, "limit": limit,
        "notifications": sum(as_int(r, "notifications") for r in coverage_rows),
        "payload_missing": sum(as_int(r, "payload_missing") for r in coverage_rows),
        "queued_missing": sum(as_int(r, "queued_missing") for r in coverage_rows),
    }

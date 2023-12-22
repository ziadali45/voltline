"""Notification delivery: retry candidates and payload coverage."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    period_pair,
    permille_of,
    totals_of,
    typed_row,
    validate_limit,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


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
        **totals_of(coverage_rows, ("notifications", "payload_missing", "queued_missing")),
    }


def sent_hour_profile(conn: sqlite3.Connection, sent_start: date,
                      sent_end: date) -> Record:
    """Sent notifications by hour, failed attempts beside them.

    Only rows with a sent stamp have an hour; queued work is
    counted in the totals so a silent hour is not confused with
    an empty queue. Payloads are never read.
    """
    sent_bounds = period_bounds(sent_start, sent_end)
    sent_source = conn.execute(
        "SELECT CAST(strftime('%H', ns.sent_at) AS INTEGER) AS sent_hour,"
        " COUNT(*) AS sent,"
        " COALESCE(SUM(ns.channel = 'email'), 0) AS email,"
        " COALESCE(SUM(ns.channel = 'sms'), 0) AS sms,"
        " COALESCE(SUM(ns.channel = 'push'), 0) AS push,"
        " COUNT(DISTINCT ns.customer_id) AS customers"
        " FROM notifications ns WHERE ns.sent_at IS NOT NULL"
        " AND ns.sent_at >= ? AND ns.sent_at < ? GROUP BY sent_hour",
        sent_bounds).fetchall()
    queue_row = conn.execute(
        "SELECT COALESCE(SUM(status = 'queued'), 0) AS queued,"
        " COALESCE(SUM(status = 'failed'), 0) AS failed"
        " FROM notifications").fetchone()
    sent_found = {int(r["sent_hour"]): r for r in sent_source}
    sent_total = sum(int(r["sent"]) for r in sent_source)
    sent_rows: list[Record] = []
    for sent_label in range(24):
        sent_row = sent_found.get(sent_label)
        if sent_row is None:
            sent_rows.append({
                "sent_hour": sent_label, "sent": 0, "email": 0, "sms": 0,
                "push": 0, "customers": 0, "share_permille": 0})
        else:
            sent_entry = typed_row(
                sent_row, ints=("sent_hour", "sent", "email", "sms", "push",
                                "customers"))
            sent_entry["share_permille"] = permille_of(
                as_int(sent_entry, "sent"), sent_total)
            sent_rows.append(sent_entry)
    sent_peak = max(sent_rows, key=lambda r: as_int(r, "sent"))
    return {
        "period": period_pair(sent_start, sent_end), "hours": sent_rows,
        "sent": sent_total, "peak_hour": sent_peak["sent_hour"],
        "queued": int(queue_row["queued"]), "failed": int(queue_row["failed"]),
        **totals_of(sent_rows, ("email", "sms", "push")),
    }


def sent_weekday(conn: sqlite3.Connection, nday_start: date,
                 nday_end: date) -> Record:
    """Sent notifications by weekday, channel reach beside volume.

    Weekend sends that nobody opens still cost channel fees; the
    weekday shape shows whether delivery effort follows the
    working week or spills into it. Payload text is never read.
    """
    nday_bounds = period_bounds(nday_start, nday_end)
    nday_source = conn.execute(
        "SELECT CAST(strftime('%w', nw.sent_at) AS INTEGER) AS weekday, COUNT(*) AS sent,"
        " COALESCE(SUM(nw.channel = 'email'), 0) AS email,"
        " COALESCE(SUM(nw.channel = 'sms'), 0) AS sms,"
        " COALESCE(SUM(nw.channel = 'push'), 0) AS push,"
        " COUNT(DISTINCT nw.customer_id) AS customers,"
        " COUNT(DISTINCT nw.template) AS templates"
        " FROM notifications nw WHERE nw.status = 'sent'"
        " AND nw.sent_at >= ? AND nw.sent_at < ? GROUP BY weekday",
        nday_bounds).fetchall()
    nday_found = {int(r["weekday"]): r for r in nday_source}
    nday_total = sum(int(r["sent"]) for r in nday_source)
    nday_rows: list[Record] = []
    for nday_number, nday_label in ((1, "monday"), (2, "tuesday"), (3, "wednesday"),
                                    (4, "thursday"), (5, "friday"),
                                    (6, "saturday"), (0, "sunday")):
        nday_row = nday_found.get(nday_number)
        if nday_row is None:
            nday_rows.append({
                "weekday": nday_label, "sent": 0, "email": 0, "sms": 0,
                "push": 0, "customers": 0, "templates": 0, "share_permille": 0})
        else:
            nday_entry = typed_row(
                nday_row, ints=("sent", "email", "sms", "push",
                                "customers", "templates"))
            nday_entry["weekday"] = nday_label
            nday_entry["share_permille"] = permille_of(
                as_int(nday_entry, "sent"), nday_total)
            nday_rows.append(nday_entry)
    nday_busiest = max(nday_rows, key=lambda r: as_int(r, "sent"))
    nday_backlog = conn.execute(
        "SELECT COALESCE(SUM(nq.status = 'queued'), 0) AS queued,"
        " COALESCE(SUM(nq.status = 'failed'), 0) AS failed FROM notifications nq"
    ).fetchone()
    return {
        "period": period_pair(nday_start, nday_end), "weekdays": nday_rows,
        "sent": nday_total, "busiest_weekday": nday_busiest["weekday"],
        "weekend_sent": as_int(nday_rows[5], "sent") + as_int(nday_rows[6], "sent"),
        "queued": int(nday_backlog["queued"]), "failed": int(nday_backlog["failed"]),
        **totals_of(nday_rows, ("email", "sms", "push")),
    }

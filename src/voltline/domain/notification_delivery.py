"""Notification delivery: retry candidates and payload coverage."""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, permille_of, typed_row, validate_limit
from voltline.store import Record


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

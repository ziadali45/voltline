"""Firmware campaigns and customer notifications.

A campaign enrols charge points as targets; rolling it out marks
targets updating, and each target reports updated (which stamps the
charge point's firmware version) or failed. Rollback restores the
recorded previous version. Notifications are queued records with a
delivery outcome recorded by the operator's messaging system; Voltline
itself sends nothing, and says so.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import (
    apply,
    as_int,
    as_opt_str,
    insert,
    load,
    require_status,
    transition,
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, resolve_moment


def create_campaign(
    conn: sqlite3.Connection,
    *,
    actor: str,
    name: str,
    target_version: str,
    scheduled_for: date | None = None,
    notes: str | None = None,
) -> Record:
    return insert(
        conn,
        "firmware_campaign",
        actor,
        name=name,
        target_version=target_version,
        status="draft",
        scheduled_for=scheduled_for.isoformat() if scheduled_for else None,
        notes=notes,
    )


def enrol_charge_point(
    conn: sqlite3.Connection, campaign_id: int, charge_point_id: int, *, actor: str
) -> Record:
    with transaction(conn):
        campaign = load(conn, "firmware_campaign", campaign_id)
        require_status(campaign, "firmware_campaign", ("draft", "rolling"), "enrol into")
        enrolled_point = load(conn, "charge_point", charge_point_id)
        if enrolled_point.get("firmware_version") == campaign["target_version"]:
            raise ConflictError(
                f"charge point {charge_point_id} already runs {campaign['target_version']}",
                code="already_current",
            )
        return insert(
            conn,
            "campaign_target",
            actor,
            campaign_id=campaign_id,
            charge_point_id=charge_point_id,
            status="pending",
            previous_version=as_opt_str(enrolled_point, "firmware_version"),
        )


def roll_out_campaign(conn: sqlite3.Connection, campaign_id: int, *, actor: str) -> Record:
    with transaction(conn):
        campaign = load(conn, "firmware_campaign", campaign_id)
        require_status(campaign, "firmware_campaign", ("draft",), "roll out")
        targets = conn.execute(
            "SELECT id FROM campaign_targets WHERE campaign_id = ?"
            " AND status = 'pending' ORDER BY id",
            (campaign_id,),
        ).fetchall()
        if not targets:
            raise ConflictError(f"campaign {campaign_id} has no pending targets", code="no_targets")
        for row in targets:
            apply(conn, "campaign_target", int(row["id"]), actor, status="updating")
        rolling_campaign = apply(conn, "firmware_campaign", campaign_id, actor, status="rolling")
    return {**rolling_campaign, "targets_updating": len(targets)}


def report_target(
    conn: sqlite3.Connection,
    target_id: int,
    outcome: str,
    *,
    actor: str,
    moment: datetime | None = None,
) -> Record:
    """Record a target outcome; success stamps the charge point firmware."""
    if outcome not in {"updated", "failed"}:
        raise ValidationError(f"unknown target outcome {outcome!r}", code="bad_outcome")
    with transaction(conn):
        target = load(conn, "campaign_target", target_id)
        require_status(target, "campaign_target", ("updating", "pending"), "report")
        campaign = load(conn, "firmware_campaign", as_int(target, "campaign_id"))
        reported_target = apply(
            conn,
            "campaign_target",
            target_id,
            actor,
            status=outcome,
            reported_at=format_ts(resolve_moment(moment)),
        )
        if outcome == "updated":
            apply(
                conn,
                "charge_point",
                as_int(target, "charge_point_id"),
                actor,
                firmware_version=campaign["target_version"],
            )
        remaining = conn.execute(
            "SELECT COUNT(*) AS n FROM campaign_targets WHERE campaign_id = ?"
            " AND status IN ('pending', 'updating')",
            (as_int(target, "campaign_id"),),
        ).fetchone()
        if int(remaining["n"]) == 0 and campaign["status"] == "rolling":
            apply(
                conn, "firmware_campaign", as_int(target, "campaign_id"), actor, status="completed"
            )
    return reported_target


def roll_back_campaign(conn: sqlite3.Connection, campaign_id: int, *, actor: str) -> Record:
    """Restore previous firmware versions on updated targets."""
    with transaction(conn):
        campaign = load(conn, "firmware_campaign", campaign_id)
        require_status(campaign, "firmware_campaign", ("rolling", "completed"), "roll back")
        targets = conn.execute(
            "SELECT id, charge_point_id, previous_version FROM campaign_targets"
            " WHERE campaign_id = ? AND status = 'updated' ORDER BY id",
            (campaign_id,),
        ).fetchall()
        for row in targets:
            apply(
                conn,
                "charge_point",
                int(row["charge_point_id"]),
                actor,
                firmware_version=row["previous_version"],
            )
            apply(conn, "campaign_target", int(row["id"]), actor, status="rolled_back")
        rolled_back_campaign = apply(
            conn, "firmware_campaign", campaign_id, actor, status="rolled_back"
        )
    return {**rolled_back_campaign, "targets_rolled_back": len(targets)}


def queue_notification(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    channel: str,
    template: str,
    payload_summary: str | None = None,
) -> Record:
    with transaction(conn):
        notified_customer = load(conn, "customer", customer_id)
        return insert(
            conn,
            "notification",
            actor,
            customer_id=as_int(notified_customer, "id"),
            channel=channel,
            template=template,
            status="queued",
            payload_summary=payload_summary,
        )


def mark_notification(
    conn: sqlite3.Connection,
    notification_id: int,
    outcome: str,
    *,
    actor: str,
    moment: datetime | None = None,
) -> Record:
    if outcome not in {"sent", "failed"}:
        raise ValidationError(f"unknown notification outcome {outcome!r}", code="bad_outcome")
    sent_values: dict[str, object] = {}
    if outcome == "sent":
        sent_values["sent_at"] = format_ts(resolve_moment(moment))
    return transition(
        conn,
        "notification",
        notification_id,
        target=outcome,
        actor=actor,
        allowed=("queued",),
        verb="mark",
        **sent_values,
    )

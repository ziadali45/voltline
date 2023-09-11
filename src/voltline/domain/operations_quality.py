"""Operations quality: maintenance backlog, notifications, campaigns, tariffs."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, count_by, load, period_pair, permille_of, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def maintenance_backlog_burndown(conn: sqlite3.Connection, today: date,
                                 backlog_horizon_days: int = 14) -> Record:
    """Open maintenance jobs by urgency, with a clearing rate.

    Buckets are overdue, due within the horizon and later. The
    required rate is what clearing overdue plus horizon work inside
    the horizon takes, in milli-jobs and estimated cents per day;
    it is arithmetic on the backlog, not a staffing promise.
    """
    if backlog_horizon_days not in range(1, 366):
        raise ValidationError(
            "horizon days must be 1 to 365", code="bad_horizon")
    horizon_end = today + timedelta(days=backlog_horizon_days)
    backlog_rows = conn.execute(
        "SELECT id, scheduled_for, technician, estimated_cost_cents, status"
        " FROM maintenance_jobs"
        " WHERE status IN ('scheduled', 'in_progress') ORDER BY scheduled_for, id").fetchall()
    buckets: dict[str, Record] = {
        label: {"bucket": label, "jobs": 0, "estimated_cost_cents": 0,
                "unassigned": 0}
        for label in ("overdue", "due_horizon", "later")}
    technicians: dict[str, int] = {}
    for backlog_row in backlog_rows:
        scheduled = date.fromisoformat(str(backlog_row["scheduled_for"]))
        label = ("overdue" if scheduled < today else
                 "due_horizon" if scheduled <= horizon_end else "later")
        backlog_bucket = buckets[label]
        backlog_bucket["jobs"] = as_int(backlog_bucket, "jobs") + 1
        backlog_bucket["estimated_cost_cents"] = (
            as_int(backlog_bucket, "estimated_cost_cents")
            + int(backlog_row["estimated_cost_cents"]))
        technician = backlog_row["technician"]
        if technician:
            technicians[str(technician)] = technicians.get(str(technician), 0) + 1
        else:
            backlog_bucket["unassigned"] = as_int(backlog_bucket, "unassigned") + 1
    clearing_jobs = (as_int(buckets["overdue"], "jobs")
                     + as_int(buckets["due_horizon"], "jobs"))
    clearing_cost = (as_int(buckets["overdue"], "estimated_cost_cents")
                     + as_int(buckets["due_horizon"], "estimated_cost_cents"))
    return {
        "as_of": today.isoformat(), "horizon_days": backlog_horizon_days,
        "horizon_end": horizon_end.isoformat(),
        "open_jobs": len(backlog_rows),
        "buckets": [buckets[label]
                    for label in ("overdue", "due_horizon", "later")],
        "estimated_cost_cents": sum(as_int(b, "estimated_cost_cents") for b in buckets.values()),
        "unassigned_jobs": sum(as_int(b, "unassigned") for b in buckets.values()),
        "jobs_by_technician": technicians,
        "oldest_scheduled_for": (backlog_rows[0]["scheduled_for"]
                                 if backlog_rows else None),
        "clearing_jobs": clearing_jobs,
        "required_milli_jobs_per_day": average_milli(clearing_jobs, backlog_horizon_days)
        if clearing_jobs else 0,
        "required_cost_cents_per_day": round_ratio(clearing_cost, backlog_horizon_days)
        if clearing_cost else 0,
        "basis": "scheduled/in-progress jobs; rate clears overdue+horizon",
    }


def notification_delivery_audit(conn: sqlite3.Connection, audit_start: date,
                                audit_end: date, limit: int = 21) -> Record:
    """Notifications created in period, by outcome, channel and template.

    Delivery lag is created_at to sent_at for sent messages. Payload
    summaries are never selected: this is delivery shape, not content.
    Failure share is failed over decided (sent plus failed).
    """
    validate_limit(limit, maximum=153)
    delivery_bounds = period_bounds(audit_start, audit_end)
    delivery_rows = conn.execute(
        "SELECT id, channel, template, status, created_at, sent_at,"
        " customer_id FROM notifications"
        " WHERE created_at >= ? AND created_at < ? ORDER BY id", delivery_bounds).fetchall()
    status_counts = count_by(
        (row["status"] for row in delivery_rows),
        ("queued", "sent", "failed"))
    delivery_channels: dict[str, Record] = {}
    delivery_templates: dict[str, Record] = {}
    lag_minutes: list[int] = []
    queued_oldest: str | None = None
    for delivery_row in delivery_rows:
        for tally, key in ((delivery_channels, "channel"), (delivery_templates, "template")):
            label = str(delivery_row[key])
            tally_entry = tally.setdefault(label, {
                key: label, "total": 0, "queued": 0, "sent": 0, "failed": 0})
            tally_entry["total"] = as_int(tally_entry, "total") + 1
            status = str(delivery_row["status"])
            tally_entry[status] = as_int(tally_entry, status) + 1
        if delivery_row["status"] == "sent" and delivery_row["sent_at"]:
            lag_minutes.append(int((
                parse_ts(str(delivery_row["sent_at"]))
                - parse_ts(str(delivery_row["created_at"])))
                .total_seconds() // 60))
        if delivery_row["status"] == "queued" and (
                queued_oldest is None
                or str(delivery_row["created_at"]) < queued_oldest):
            queued_oldest = str(delivery_row["created_at"])
    decided = status_counts["sent"] + status_counts["failed"]
    channel_rows = sorted(delivery_channels.values(),
                          key=lambda ch: (-as_int(ch, "total"), str(ch["channel"])))
    template_rows = sorted(delivery_templates.values(),
                           key=lambda tp: (-as_int(tp, "total"), str(tp["template"])))
    for tally_entry in channel_rows + template_rows:
        tally_entry["failure_permille"] = permille_of(
            as_int(tally_entry, "failed"),
            as_int(tally_entry, "sent") + as_int(tally_entry, "failed"))
    return {
        "period": period_pair(audit_start, audit_end), "notifications": len(delivery_rows),
        "status_counts": status_counts,
        "failure_permille": permille_of(status_counts["failed"], decided),
        "sent_with_lag": len(lag_minutes),
        "average_lag_milli_minutes": (average_milli(sum(lag_minutes),
                                                    len(lag_minutes))
                                      if lag_minutes else 0),
        "max_lag_minutes": max(lag_minutes, default=0),
        "queued_oldest_created_at": queued_oldest,
        "by_channel": channel_rows[:limit],
        "by_template": template_rows[:limit],
        "channel_count": len(channel_rows),
        "template_count": len(template_rows),
        "customers_notified": len({int(row["customer_id"])
                                   for row in delivery_rows}),
        "limit": limit, "truncated": len(channel_rows) > limit
        or len(template_rows) > limit,
        "basis": "notifications by created_at; payloads never selected",
    }


def campaign_target_audit(conn: sqlite3.Connection, campaign_id: int, limit: int = 22) -> Record:
    """One campaign's targets: outcomes, remaining points, blockers.

    Remaining targets on faulted or offline charge points are named
    as blocked, since rolling firmware to them is unlikely to land
    until the point recovers. Previous-version mix shows what the
    fleet is being moved from.
    """
    validate_limit(limit, maximum=142)
    audit_campaign = load(conn, "firmware_campaign", campaign_id)
    target_rows = conn.execute(
        "SELECT ct.id AS target_id, ct.status AS target_status,"
        " ct.previous_version AS previous_version, ct.reported_at AS reported_at,"
        " target_unit.id AS charge_point_id, target_unit.serial AS serial,"
        " target_unit.status AS charge_point_status,"
        " target_unit.firmware_version AS firmware_version, depot.code AS site_code"
        " FROM campaign_targets ct JOIN charge_points target_unit"
        " ON target_unit.id = ct.charge_point_id JOIN sites depot"
        " ON depot.id = target_unit.site_id"
        " WHERE ct.campaign_id = ? ORDER BY ct.id",
        (campaign_id,)).fetchall()
    status_counts = count_by(
        (row["target_status"] for row in target_rows),
        ("pending", "updating", "updated", "failed", "rolled_back"))
    remaining = [{
        "target_id": row["target_id"], "charge_point_id": row["charge_point_id"],
        "serial": row["serial"], "site_code": row["site_code"], "target_status": row["target_status"],
        "charge_point_status": row["charge_point_status"],
        "previous_version": row["previous_version"],
        "blocked": row["charge_point_status"] in ("faulted", "offline"),
    } for row in target_rows
        if row["target_status"] in ("pending", "updating")]
    decided = (status_counts["updated"] + status_counts["failed"]
               + status_counts["rolled_back"])
    return {
        "campaign_id": campaign_id, "name": audit_campaign["name"],
        "target_version": audit_campaign["target_version"],
        "campaign_status": audit_campaign["status"],
        "scheduled_for": audit_campaign["scheduled_for"],
        "targets": len(target_rows), "status_counts": status_counts,
        "decided": decided, "remaining": len(remaining),
        "updated_permille_of_targets": permille_of(
            status_counts["updated"], len(target_rows)),
        "success_permille_of_decided": permille_of(
            status_counts["updated"], decided),
        "previous_versions": count_by(
            str(row["previous_version"] or "unknown")
            for row in target_rows),
        "sites": count_by(row["site_code"] for row in target_rows),
        "remaining_targets": remaining[:limit],
        "blocked_remaining": sum(1 for entry in remaining
                                 if entry["blocked"]),
        "limit": limit, "truncated": len(remaining) > limit,
        "basis": "targets joined to charge point and site state",
    }

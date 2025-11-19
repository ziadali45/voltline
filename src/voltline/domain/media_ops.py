"""Media operations: enquiries, deadlines and asset rights."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    horizon_after,
    horizon_window,
    insert,
    load,
    require_status,
    require_text,
    sweep_due,
)
from voltline.errors import ValidationError
from voltline.specs_media import ASSET_KINDS
from voltline.store import Record, transaction


def log_enquiry(conn: sqlite3.Connection, *, actor: str, outlet: str,
                journalist: str, topic: str, received_on: date,
                deadline_on: date) -> Record:
    """Log a press enquiry with its deadline."""
    if deadline_on < received_on:
        raise ValidationError("deadline before receipt",
                              code="deadline_before_received")
    named_outlet = require_text(outlet, "an enquiry names its outlet",
                                code="blank_outlet")
    named_journalist = require_text(
        journalist, "an enquiry names its journalist",
        code="blank_journalist")
    stated_topic = require_text(topic, "an enquiry states its topic",
                                code="blank_topic")
    with transaction(conn):
        return insert(conn, "press_enquiry", actor, status="open",
                      outlet=named_outlet, journalist=named_journalist,
                      topic=stated_topic,
                      received_on=received_on.isoformat(),
                      deadline_on=deadline_on.isoformat())


def respond_enquiry(conn: sqlite3.Connection, enquiry_id: int, *,
                    actor: str, responded_on: date,
                    declined: bool = False) -> Record:
    """Respond to or decline a press enquiry."""
    with transaction(conn):
        enquiry = load(conn, "press_enquiry", enquiry_id)
        require_status(enquiry, "press_enquiry", ("open",), "respond")
        return apply(conn, "press_enquiry", enquiry_id, actor,
                     status="declined" if declined else "responded",
                     responded_on=responded_on.isoformat())


def register_asset(conn: sqlite3.Connection, *, actor: str, kind: str, title: str, storage_ref: str,
                   rights_expire_on: date,
                   site_id: int | None = None) -> Record:
    """Register a media asset with its rights expiry."""
    if kind not in ASSET_KINDS:
        raise ValidationError(f"unknown asset kind {kind!r}",
                              code="bad_asset_kind")
    asset_title = require_text(title, "an asset carries its title",
                               code="blank_asset_title")
    asset_ref = require_text(storage_ref,
                             "an asset states where it lives",
                             code="blank_storage_ref")
    with transaction(conn):
        linked_site_id = None
        if site_id is not None:
            linked = load(conn, "site", site_id)
            linked_site_id = as_int(linked, "id")
        return insert(conn, "media_asset", actor,
                      site_id=linked_site_id, status="active",
                      kind=kind, title=asset_title,
                      storage_ref=asset_ref,
                      rights_expire_on=rights_expire_on.isoformat())


def expire_assets(conn: sqlite3.Connection, today: date, *, actor: str) -> Record:
    """Expire media assets past their rights date."""
    ids = sweep_due(conn, "media_asset", actor=actor,
                    date_field="rights_expire_on", before=today,
                    from_statuses=("active",), target="expired")
    return {"expired": len(ids), "today": today.isoformat()}


def deadlines_due(conn: sqlite3.Connection, today: date, *,
                  within_days: int = 7) -> Record:
    """Open enquiries with deadlines in the horizon."""
    window = horizon_window(today, within_days)
    horizon = horizon_after(today, within_days).isoformat()
    rows = conn.execute(
        "SELECT * FROM press_enquiries WHERE status = 'open'"
        " AND deadline_on <= ? ORDER BY deadline_on",
        (horizon,)).fetchall()
    return {"enquiry_count": len(rows), **window,
            "enquiries": [dict(row) for row in rows]}


def media_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Enquiries and assets in a period."""
    media_period = checked_period(start, end)
    enquiries = conn.execute(
        "SELECT status, COUNT(*) AS n FROM press_enquiries"
        " WHERE received_on >= ? AND received_on <= ? GROUP BY status",
        (media_period[0], media_period[1])).fetchall()
    assets = conn.execute(
        "SELECT kind, COUNT(*) AS n FROM media_assets"
        " WHERE rights_expire_on >= ? AND rights_expire_on <= ?"
        " GROUP BY kind",
        (media_period[0], media_period[1])).fetchall()
    return {"period": media_period,
            "enquiry_count": sum(int(row["n"]) for row in enquiries),
            "enquiries_by_status": {row["status"]: int(row["n"])
                                    for row in enquiries},
            "asset_count": sum(int(row["n"]) for row in assets),
            "assets_by_kind": {row["kind"]: int(row["n"])
                               for row in assets}}

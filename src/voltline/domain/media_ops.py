"""Media operations: enquiries, deadlines and asset rights."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    checked_period,
    grouped_counts,
    insert,
    load,
    require_choice,
    require_text,
    rows_total,
    sweep_due,
)
from voltline.domain.family import due_listing, move_record, refuse_when
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.specs_media import ASSET_KINDS
from voltline.store import Record, transaction


def log_enquiry(conn: sqlite3.Connection, *, actor: str, outlet: str, journalist: str,
                topic: str, received_on: date, deadline_on: date) -> Record:
    """Log a press enquiry with its deadline."""
    refuse_when(deadline_on < received_on, "deadline before receipt",
                code="deadline_before_received", error=ValidationError)
    with transaction(conn):
        return insert(conn, "press_enquiry", actor, status="open",
                      outlet=require_text(outlet, "an enquiry names its outlet",
                                          code="blank_outlet"),
                      journalist=require_text(journalist, "an enquiry names its journalist",
                                              code="blank_journalist"),
                      topic=require_text(topic, "an enquiry states its topic", code="blank_topic"),
                      received_on=received_on.isoformat(), deadline_on=deadline_on.isoformat())


def respond_enquiry(conn: sqlite3.Connection, enquiry_id: int, *, actor: str,
                    responded_on: date, declined: bool = False) -> Record:
    """Respond to or decline a press enquiry."""
    return move_record(conn, "press_enquiry", enquiry_id, actor, ("open",),
                       "declined" if declined else "responded",
                       f"cannot respond press_enquiry {enquiry_id} while it is"
                       " {status} (allowed: open)", code="invalid_state",
                       responded_on=responded_on.isoformat())


def register_asset(conn: sqlite3.Connection, *, actor: str, kind: str, title: str,
                   storage_ref: str, rights_expire_on: date,
                   site_id: int | None = None) -> Record:
    """Register a media asset with its rights expiry."""
    require_choice(kind, ASSET_KINDS, "asset kind", code="bad_asset_kind")
    with transaction(conn):
        linked_site_id = as_int(load(conn, "site", site_id), "id") if site_id is not None else None
        return insert(conn, "media_asset", actor, site_id=linked_site_id, status="active",
                      kind=kind,
                      title=require_text(title, "an asset carries its title",
                                         code="blank_asset_title"),
                      storage_ref=require_text(storage_ref, "an asset states where it lives",
                                               code="blank_storage_ref"),
                      rights_expire_on=rights_expire_on.isoformat())


def expire_assets(conn: sqlite3.Connection, today: date, *, actor: str) -> Record:
    """Expire media assets past their rights date."""
    ids = sweep_due(conn, "media_asset", actor=actor, date_field="rights_expire_on",
                    before=today, from_statuses=("active",), target="expired")
    return {"expired": len(ids), "today": today.isoformat()}


def deadlines_due(conn: sqlite3.Connection, today: date, *, within_days: int = 7) -> Record:
    """Open enquiries with deadlines in the horizon."""
    return due_listing(conn, today, within_days, "press_enquiry", statuses=("open",),
                       date_field="deadline_on", count_key="enquiry_count",
                       rows_key="enquiries")


def media_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Enquiries and assets in a period."""
    period = checked_period(start, end)
    enquiries = grouped_rows(conn, "press_enquiry", "status", date_field="received_on",
                             period=period)
    assets = grouped_rows(conn, "media_asset", "kind", date_field="rights_expire_on",
                          period=period)
    return {"period": period, "enquiry_count": rows_total(enquiries),
            "enquiries_by_status": grouped_counts(enquiries),
            "asset_count": rows_total(assets), "assets_by_kind": grouped_counts(assets, "kind")}

"""CCTV operations: cameras and footage disclosure."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, load, require_choice, require_text
from voltline.domain.family import create_child, family_report, move_record, period_trend
from voltline.specs_cctv import REQUESTER_KINDS
from voltline.store import Record


def register_camera(conn: sqlite3.Connection, *, actor: str, site_id: int, label: str,
                    retention_days: int, installed_on: date) -> Record:
    """Register a security camera."""
    return create_child(conn, actor, "cctv_camera", "site", site_id, "site_id",
                        label=require_text(label, "a camera carries a label",
                                           code="blank_camera_label"),
                        status="recording", retention_days=retention_days,
                        installed_on=installed_on.isoformat())


def request_footage(conn: sqlite3.Connection, camera_id: int, *, actor: str, requester: str,
                    incident_on: date, requested_on: date) -> Record:
    """Request footage; expired footage is refused at once."""
    require_choice(requester, REQUESTER_KINDS, "requester", code="bad_requester")
    camera = load(conn, "cctv_camera", camera_id)
    expired = requested_on > incident_on + timedelta(days=as_int(camera, "retention_days"))
    return create_child(conn, actor, "footage_request", "cctv_camera", camera_id,
                        "cctv_camera_id", requester=requester,
                        status="expired" if expired else "requested",
                        incident_on=incident_on.isoformat(),
                        requested_on=requested_on.isoformat())


def disclose_footage(conn: sqlite3.Connection, request_id: int, *, actor: str) -> Record:
    """Disclose requested footage."""
    return move_record(conn, "footage_request", request_id, actor, ("requested",),
                       "disclosed",
                       verb="disclose")


def cctv_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cameras recording and requests in a period."""
    return family_report(conn, start, end, "cctv_camera", "footage_request",
                         child_group="status", child_date="requested_on",
                         count_key="camera_count", good_status="recording",
                         permille_key="recording_permille", child_count_key="request_count",
                         child_share=("expired_count", "expired"))


def cctv_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cctv trend against the previous equal period.

    The cctv metrics for ``start``..``end`` beside the equal
    window before it, one delta per cctv metric.
    """
    return period_trend(conn, start, end, cctv_report)

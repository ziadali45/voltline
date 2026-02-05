"""CCTV operations: cameras and footage disclosure."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_cctv import REQUESTER_KINDS
from voltline.store import Record, transaction


def register_camera(conn: sqlite3.Connection, *, actor: str,
                    site_id: int, label: str,
                    retention_days: int,
                    installed_on: date) -> Record:
    """Register a security camera."""
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "cctv_camera", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "a camera carries a label",
                          code="blank_camera_label"),
                      status="recording",
                      retention_days=retention_days,
                      installed_on=installed_on.isoformat())


def request_footage(conn: sqlite3.Connection, camera_id: int, *,
                    actor: str, requester: str,
                    incident_on: date,
                    requested_on: date) -> Record:
    """Request footage; expired footage is refused at once."""
    if requester not in REQUESTER_KINDS:
        raise ValidationError(f"unknown requester {requester!r}",
                              code="bad_requester")
    with transaction(conn):
        camera = load(conn, "cctv_camera", camera_id)
        retention = as_int(camera, "retention_days")
        expired = requested_on > incident_on + timedelta(
            days=retention)
        return insert(conn, "footage_request", actor,
                      cctv_camera_id=camera_id,
                      requester=requester,
                      status="expired" if expired else "requested",
                      incident_on=incident_on.isoformat(),
                      requested_on=requested_on.isoformat())


def disclose_footage(conn: sqlite3.Connection, request_id: int, *,
                     actor: str) -> Record:
    """Disclose requested footage."""
    with transaction(conn):
        request = load(conn, "footage_request", request_id)
        require_status(request, "footage_request",
                       ("requested",), "disclose")
        return apply(conn, "footage_request", request_id, actor,
                     status="disclosed")


def cctv_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cameras recording and requests in a period."""
    cctv_period = checked_period(start, end)
    cameras = conn.execute(
        "SELECT status, COUNT(*) AS n FROM cctv_cameras"
        " GROUP BY status").fetchall()
    requests = conn.execute(
        "SELECT status, COUNT(*) AS n FROM footage_requests"
        " WHERE requested_on >= ? AND requested_on <= ?"
        " GROUP BY status",
        (cctv_period[0], cctv_period[1])).fetchall()
    total = sum(int(row["n"]) for row in cameras)
    return {"period": cctv_period, "camera_count": total,
            "recording_permille": permille_of(
                sum(int(row["n"]) for row in cameras
                    if row["status"] == "recording"), total),
            "request_count": sum(int(row["n"]) for row in requests),
            "expired_count": sum(
                int(row["n"]) for row in requests
                if row["status"] == "expired")}

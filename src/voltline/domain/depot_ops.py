"""Depot operations: bays, movements, washes, fuel."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_depot import BAY_KINDS, MOVEMENT_KINDS
from voltline.store import Record, transaction

WASH_PRICES = {"exterior": 800, "interior": 1_200, "full": 1_800}


def register_bay(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, bay_code: str, kind: str) -> Record:
    """Register a depot bay."""
    if kind not in BAY_KINDS:
        raise ValidationError(f"unknown bay kind {kind!r}",
                              code="bad_bay_kind")
    named_bay = require_text(bay_code, "a bay needs its code",
                             code="blank_bay_code")
    with transaction(conn):
        site = load(conn, "site", site_id)
        clash = conn.execute(
            "SELECT id FROM depot_bays WHERE site_id = ?"
            " AND bay_code = ?", (site_id, named_bay)).fetchone()
        if clash is not None:
            raise StateError("bay code already used at this site",
                             code="bay_code_taken")
        return insert(conn, "depot_bay", actor,
                      site_id=as_int(site, "id"), bay_code=named_bay,
                      kind=kind, status="free")


def occupy_bay(conn: sqlite3.Connection, bay_id: int, *,
               actor: str) -> Record:
    """Mark a free bay occupied."""
    with transaction(conn):
        bay = load(conn, "depot_bay", bay_id)
        require_status(bay, "depot_bay", ("free",), "occupy")
        return apply(conn, "depot_bay", bay_id, actor,
                     status="occupied")


def free_bay(conn: sqlite3.Connection, bay_id: int, *,
             actor: str) -> Record:
    """Mark an occupied bay free."""
    with transaction(conn):
        bay = load(conn, "depot_bay", bay_id)
        require_status(bay, "depot_bay", ("occupied",), "free")
        return apply(conn, "depot_bay", bay_id, actor, status="free")


def log_movement(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, registration: str, kind: str,
                 moved_on: date, odometer_km: int) -> Record:
    """Log a vehicle movement with odometer reading."""
    if kind not in MOVEMENT_KINDS:
        raise ValidationError(f"unknown movement kind {kind!r}",
                              code="bad_movement_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "vehicle_movement", actor,
                      site_id=as_int(site, "id"),
                      registration=require_text(
                          registration, "a movement names its vehicle",
                          code="blank_registration"),
                      kind=kind, moved_on=moved_on.isoformat(),
                      odometer_km=odometer_km)

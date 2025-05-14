"""Solar operations: arrays, readings and export settlements.

A reading's exported energy can never exceed what was generated;
self-consumption is the difference, computed once at recording.
Settlements sum a period's readings in one query and price the
export, so a corrected reading before issue flows through.
"""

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
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

MOUNTINGS = ("canopy", "roof", "ground")


def register_array(conn: sqlite3.Connection, *, actor: str, site_id: int,
                   name: str, mounting: str, capacity_kw: int,
                   panel_count: int, installed_on: date) -> Record:
    """Register a planned solar array at a site."""
    if mounting not in MOUNTINGS:
        raise ValidationError(f"unknown mounting {mounting!r}",
                              code="bad_mounting")
    if capacity_kw < 1:
        raise ValidationError("capacity must be positive",
                              code="bad_capacity_kw")
    if panel_count < 1:
        raise ValidationError("an array has at least one panel",
                              code="bad_panel_count")
    array_name = require_text(name, "an array carries its name",
                              code="blank_array_name")
    with transaction(conn):
        array_site = load(conn, "site", site_id)
        return insert(conn, "solar_array", actor,
                      site_id=as_int(array_site, "id"), status="planned",
                      name=array_name, mounting=mounting,
                      capacity_kw=capacity_kw, panel_count=panel_count,
                      installed_on=installed_on.isoformat())


def set_array_status(conn: sqlite3.Connection, array_id: int, *,
                     actor: str, status: str) -> Record:
    """Activate, degrade or decommission an array."""
    if status not in ("active", "degraded", "decommissioned"):
        raise ValidationError(f"cannot move an array to {status!r}",
                              code="bad_array_status")
    allowed = ("planned", "degraded") if status == "active" else \
        ("active", "degraded", "planned")
    return transition(conn, "solar_array", array_id, actor=actor,
                      allowed=allowed, target=status, verb="move")


def record_reading(conn: sqlite3.Connection, array_id: int, *,
                   actor: str, reading_on: date, generated_mwh: int,
                   exported_mwh: int) -> Record:
    """Record a day's generation; export cannot exceed generation."""
    if generated_mwh < 0 or exported_mwh < 0:
        raise ValidationError("generation figures must not be negative",
                              code="bad_generation")
    if exported_mwh > generated_mwh:
        raise ValidationError("exported energy exceeds generation",
                              code="export_exceeds_generation")
    with transaction(conn):
        array = load(conn, "solar_array", array_id)
        require_status(array, "solar_array", ("active", "degraded"),
                       "record readings for")
        clash = conn.execute(
            "SELECT id FROM generation_readings WHERE solar_array_id = ?"
            " AND reading_on = ?", (array_id, reading_on.isoformat())
        ).fetchone()
        if clash is not None:
            raise StateError(f"reading {clash['id']} already covers "
                             f"{reading_on.isoformat()}",
                             code="reading_exists")
        return insert(conn, "generation_reading", actor,
                      solar_array_id=array_id, status="recorded",
                      reading_on=reading_on.isoformat(),
                      generated_mwh=generated_mwh,
                      exported_mwh=exported_mwh,
                      self_consumed_mwh=generated_mwh - exported_mwh)


def correct_reading(conn: sqlite3.Connection, reading_id: int, *,
                    actor: str, generated_mwh: int,
                    exported_mwh: int) -> Record:
    """Correct a reading's figures, keeping the balance identity."""
    if exported_mwh > generated_mwh or generated_mwh < 0:
        raise ValidationError("exported energy exceeds generation",
                              code="export_exceeds_generation")
    with transaction(conn):
        load(conn, "generation_reading", reading_id)
        return apply(conn, "generation_reading", reading_id, actor,
                     status="corrected", generated_mwh=generated_mwh,
                     exported_mwh=exported_mwh,
                     self_consumed_mwh=generated_mwh - exported_mwh)

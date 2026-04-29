"""Fence operations: sections, breaches, repairs."""

from __future__ import annotations

import sqlite3
from datetime import date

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
from voltline.specs_fences import FENCE_KINDS, REPAIR_KINDS
from voltline.store import Record, transaction


def register_section(conn: sqlite3.Connection, *, actor: str,
                     site_id: int, location: str, kind: str,
                     length_m: int) -> Record:
    """Register a fence section."""
    if kind not in FENCE_KINDS:
        raise ValidationError(f"unknown fence kind {kind!r}",
                              code="bad_fence_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "fence_section", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location, "a section names its location",
                          code="blank_fence_location"),
                      kind=kind, status="sound",
                      length_m=length_m)


def report_breach(conn: sqlite3.Connection, section_id: int, *,
                  actor: str) -> Record:
    """Mark a fence section breached."""
    with transaction(conn):
        section = load(conn, "fence_section", section_id)
        require_status(section, "fence_section",
                       ("sound", "overgrown"), "report a breach on")
        return apply(conn, "fence_section", section_id, actor,
                     status="breached")


def repair_section(conn: sqlite3.Connection, section_id: int, *,
                   actor: str, kind: str, repaired_on: date,
                   cost_cents: int) -> Record:
    """Repair a fence section."""
    if kind not in REPAIR_KINDS:
        raise ValidationError(f"unknown repair kind {kind!r}",
                              code="bad_repair_kind")
    with transaction(conn):
        load(conn, "fence_section", section_id)
        repair = insert(conn, "fence_repair", actor,
                        fence_section_id=section_id, kind=kind,
                        repaired_on=repaired_on.isoformat(),
                        cost_cents=cost_cents)
        apply(conn, "fence_section", section_id, actor,
              status="sound",
              last_inspected_on=repaired_on.isoformat())
        return repair


def fences_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sections sound, length and repair cost in a period."""
    fences_period = checked_period(start, end)
    sections = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(length_m) AS length"
        " FROM fence_sections GROUP BY status").fetchall()
    repairs = conn.execute(
        "SELECT kind, COUNT(*) AS n, SUM(cost_cents) AS cost"
        " FROM fence_repairs WHERE repaired_on >= ?"
        " AND repaired_on <= ? GROUP BY kind",
        (fences_period[0], fences_period[1])).fetchall()
    total = sum(int(row["n"]) for row in sections)
    return {"period": fences_period, "section_count": total,
            "sound_permille": permille_of(
                sum(int(row["n"]) for row in sections
                    if row["status"] == "sound"), total),
            "length_m": sum(int(row["length"])
                            for row in sections),
            "repair_cost_cents": sum(int(row["cost"])
                                     for row in repairs)}

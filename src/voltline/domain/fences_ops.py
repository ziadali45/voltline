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
    require_choice,
    require_status,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.queries import grouped_rows
from voltline.specs_fences import FENCE_KINDS, REPAIR_KINDS
from voltline.store import Record, transaction


def register_section(conn: sqlite3.Connection, *, actor: str,
                     site_id: int, location: str, kind: str,
                     length_m: int) -> Record:
    """Register a fence section."""
    require_choice(kind, FENCE_KINDS, "fence kind", code="bad_fence_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "fence_section", actor,
                      site_id=as_int(site, "id"), location=require_text(
                          location, "a section names its location", code="blank_fence_location"),
                      kind=kind, status="sound", length_m=length_m)


def report_breach(conn: sqlite3.Connection, section_id: int, *, actor: str) -> Record:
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
    require_choice(kind, REPAIR_KINDS, "repair kind", code="bad_repair_kind")
    with transaction(conn):
        load(conn, "fence_section", section_id)
        repair = insert(conn, "fence_repair", actor,
                        fence_section_id=section_id, kind=kind,
                        repaired_on=repaired_on.isoformat(), cost_cents=cost_cents)
        apply(conn, "fence_section", section_id, actor,
              status="sound",
              last_inspected_on=repaired_on.isoformat())
        return repair


def fences_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sections sound, length and repair cost in a period."""
    fences_period = checked_period(start, end)
    sections = grouped_rows(conn, "fence_section", "status",
                             sums=("length_m",))
    repairs = grouped_rows(
        conn, "fence_repair", "kind", date_field="repaired_on",
        period=fences_period, sums=("cost_cents",))
    total = rows_total(sections)
    return {"period": fences_period, "section_count": total,
            "sound_permille": permille_of(
                rows_share(sections, "status", "sound"), total),
            "length_m": rows_sum(sections, "length_m"),
            "repair_cost_cents": rows_sum(repairs, "cost_cents")}

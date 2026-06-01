"""Kerb operations: sections, damage, repairs."""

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
from voltline.specs_kerbs import KERB_KINDS, REPAIR_KINDS
from voltline.store import Record, transaction


def register_section(conn: sqlite3.Connection, *, actor: str,
                     site_id: int, location: str, kind: str,
                     length_m: int) -> Record:
    """Register a kerb section."""
    require_choice(kind, KERB_KINDS, "kerb kind", code="bad_kerb_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "kerb_section", actor,
                      site_id=as_int(site, "id"), location=require_text(
                          location, "a section names its location", code="blank_kerb_location"),
                      kind=kind, status="sound", length_m=length_m)


def report_damage(conn: sqlite3.Connection, section_id: int, *, actor: str) -> Record:
    """Mark a kerb section damaged."""
    with transaction(conn):
        section = load(conn, "kerb_section", section_id)
        require_status(section, "kerb_section", ("sound",),
                       "report damage on")
        return apply(conn, "kerb_section", section_id, actor,
                     status="damaged")


def repair_section(conn: sqlite3.Connection, section_id: int, *,
                   actor: str, kind: str, repaired_on: date,
                   cost_cents: int) -> Record:
    """Repair a kerb section."""
    require_choice(kind, REPAIR_KINDS, "repair kind", code="bad_repair_kind")
    with transaction(conn):
        load(conn, "kerb_section", section_id)
        repair = insert(conn, "kerb_repair", actor,
                        kerb_section_id=section_id, kind=kind,
                        repaired_on=repaired_on.isoformat(), cost_cents=cost_cents)
        apply(conn, "kerb_section", section_id, actor,
              status="sound")
        return repair


def kerbs_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sections sound, length and repair cost in a period."""
    kerbs_period = checked_period(start, end)
    sections = grouped_rows(conn, "kerb_section", "status",
                             sums=("length_m",))
    repairs = grouped_rows(
        conn, "kerb_repair", "kind", date_field="repaired_on",
        period=kerbs_period, sums=("cost_cents",))
    total = rows_total(sections)
    return {"period": kerbs_period, "section_count": total,
            "sound_permille": permille_of(
                rows_share(sections, "status", "sound"), total),
            "length_m": rows_sum(sections, "length_m"),
            "repair_cost_cents": rows_sum(repairs, "cost_cents")}

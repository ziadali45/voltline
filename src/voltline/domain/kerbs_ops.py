"""Kerb operations: sections, damage, repairs."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, move_record
from voltline.specs_kerbs import KERB_KINDS, REPAIR_KINDS
from voltline.store import Record


def register_section(conn: sqlite3.Connection, *, actor: str, site_id: int, location: str,
                     kind: str, length_m: int) -> Record:
    """Register a kerb section."""
    require_choice(kind, KERB_KINDS, "kerb kind", code="bad_kerb_kind")
    return create_child(conn, actor, "kerb_section", "site", site_id, "site_id",
                        location=require_text(location, "a section names its location",
                                              code="blank_kerb_location"),
                        kind=kind, status="sound", length_m=length_m)


def report_damage(conn: sqlite3.Connection, section_id: int, *, actor: str) -> Record:
    """Mark a kerb section damaged."""
    return move_record(conn, "kerb_section", section_id, actor, ("sound",), "damaged",
                       f"cannot report damage on kerb_section {section_id} while it is"
                       " {status} (allowed: sound)", code="invalid_state")


def repair_section(conn: sqlite3.Connection, section_id: int, *, actor: str, kind: str,
                   repaired_on: date, cost_cents: int) -> Record:
    """Repair a kerb section."""
    require_choice(kind, REPAIR_KINDS, "repair kind", code="bad_repair_kind")
    return create_child(conn, actor, "kerb_repair", "kerb_section", section_id, "kerb_section_id",
                        {"status": "sound"}, kind=kind, repaired_on=repaired_on.isoformat(),
                        cost_cents=cost_cents)


def kerbs_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sections sound, length and repair cost in a period."""
    return family_report(conn, start, end, "kerb_section", "kerb_repair",
                         child_group="kind", child_date="repaired_on", count_key="section_count",
                         good_status="sound", permille_key="sound_permille",
                         child_sums=(("repair_cost_cents", "cost_cents"),),
                         parent_sums=(("length_m", "length_m"),))

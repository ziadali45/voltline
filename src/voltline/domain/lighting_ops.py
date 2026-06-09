"""Lighting operations: fittings, failures, replacements."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, move_record
from voltline.specs_lighting import LAMP_KINDS, REPLACEMENT_REASONS
from voltline.store import Record


def register_luminaire(conn: sqlite3.Connection, *, actor: str, site_id: int, label: str,
                       lamp: str, watts: int, installed_on: date) -> Record:
    """Register a light fitting."""
    require_choice(lamp, LAMP_KINDS, "lamp kind", code="bad_lamp_kind")
    return create_child(conn, actor, "luminaire", "site", site_id, "site_id",
                        label=require_text(label, "a fitting carries a label",
                                           code="blank_fitting_label"),
                        lamp=lamp, status="working", watts=watts,
                        installed_on=installed_on.isoformat())


def report_failure(conn: sqlite3.Connection, luminaire_id: int, *, actor: str) -> Record:
    """Mark a fitting failed."""
    return move_record(conn, "luminaire", luminaire_id, actor, ("working",), "failed",
                       f"cannot report a failure on luminaire {luminaire_id} while it is"
                       " {status} (allowed: working)", code="invalid_state")


def replace_lamp(conn: sqlite3.Connection, luminaire_id: int, *, actor: str, reason: str,
                 new_lamp: str, replaced_on: date) -> Record:
    """Replace a lamp and return the fitting to working."""
    require_choice(reason, REPLACEMENT_REASONS, "reason", code="bad_replacement_reason")
    require_choice(new_lamp, LAMP_KINDS, "lamp kind", code="bad_lamp_kind")
    return create_child(conn, actor, "lamp_replacement", "luminaire", luminaire_id,
                        "luminaire_id", {"status": "working", "lamp": new_lamp},
                        reason=reason, new_lamp=new_lamp,
                        replaced_on=replaced_on.isoformat())


def lighting_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fittings working, load and replacements in a period."""
    return family_report(conn, start, end, "luminaire", "lamp_replacement",
                         child_group="reason", child_date="replaced_on",
                         count_key="fitting_count", good_status="working",
                         permille_key="working_permille", child_count_key="replacement_count",
                         parent_sums=(("connected_watts", "watts"),))

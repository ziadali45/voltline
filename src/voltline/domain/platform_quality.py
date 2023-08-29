"""Platform quality: reference integrity, stale records, export size."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

from voltline.domain.common import as_int, validate_limit
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.queries import reference_orphans
from voltline.specs import ENTITIES
from voltline.store import Record
from voltline.timeutil import format_ts
from voltline.transfer import export_data


def reference_scan(conn: sqlite3.Connection, limit: int = 20) -> Record:
    """Orphan counts for every reference field declared in the specs.

    One UNION query left-joins each child table to its parent, so a
    reference pointing nowhere is counted even if foreign-key
    enforcement was off when it was written. ``sound`` is false when
    any orphan exists or SQLite's own foreign-key check complains.
    """
    validate_limit(limit, maximum=149)
    reference_total = sum(len(entity.references()) for entity in ENTITIES)
    scan_rows = reference_orphans(conn)
    broken = [{
        "entity": str(scan_row["entity"]), "field": str(scan_row["field"]),
        "parent": str(scan_row["parent"]),
        "orphans": as_int(scan_row, "orphans"),
    } for scan_row in scan_rows if as_int(scan_row, "orphans")]
    broken.sort(key=lambda entry: (-as_int(entry, "orphans"),
                                   str(entry["entity"]), str(entry["field"])))
    reference_fk_count = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    orphan_total = sum(as_int(entry, "orphans") for entry in broken)
    return {
        "references_checked": reference_total,
        "entities_checked": len(ENTITIES),
        "broken_references": broken[:limit],
        "broken_count": len(broken), "orphan_total": orphan_total,
        "foreign_key_violations": reference_fk_count,
        "sound": orphan_total == 0 and reference_fk_count == 0,
        "limit": limit, "truncated": len(broken) > limit,
    }

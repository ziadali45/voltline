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
    broken = [
        {
            "entity": str(scan_row["entity"]),
            "field": str(scan_row["field"]),
            "parent": str(scan_row["parent"]),
            "orphans": as_int(scan_row, "orphans"),
        }
        for scan_row in scan_rows
        if as_int(scan_row, "orphans")
    ]
    broken.sort(
        key=lambda entry: (-as_int(entry, "orphans"), str(entry["entity"]), str(entry["field"]))
    )
    reference_fk_count = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    orphan_total = sum(as_int(entry, "orphans") for entry in broken)
    return {
        "references_checked": reference_total,
        "entities_checked": len(ENTITIES),
        "broken_references": broken[:limit],
        "broken_count": len(broken),
        "orphan_total": orphan_total,
        "foreign_key_violations": reference_fk_count,
        "sound": orphan_total == 0 and reference_fk_count == 0,
        "limit": limit,
        "truncated": len(broken) > limit,
    }


_STALE_CHECKS = (
    (
        "booked_reservation_past_end",
        "SELECT id, ends_at AS stamp FROM reservations"
        " WHERE status = 'booked' AND ends_at < ? ORDER BY ends_at, id",
    ),
    (
        "active_session_over_24h",
        "SELECT id, started_at AS stamp FROM sessions"
        " WHERE status = 'active' AND started_at < ? ORDER BY started_at, id",
    ),
    (
        "open_fault_past_stale_days",
        "SELECT id, reported_at AS stamp FROM faults"
        " WHERE status IN ('open', 'acknowledged', 'in_progress') AND reported_at < ?"
        " ORDER BY reported_at, id",
    ),
    (
        "maintenance_job_overdue",
        "SELECT id, scheduled_for AS stamp FROM maintenance_jobs"
        " WHERE status IN ('scheduled', 'in_progress')"
        " AND scheduled_for < ? ORDER BY scheduled_for, id",
    ),
    (
        "issued_invoice_past_due",
        "SELECT id, due_on AS stamp FROM invoices"
        " WHERE status = 'issued' AND due_on IS NOT NULL AND due_on < ?"
        " ORDER BY due_on, id",
    ),
    (
        "active_api_key_expired",
        "SELECT id, expires_at AS stamp FROM api_keys"
        " WHERE status = 'active' AND expires_at IS NOT NULL AND expires_at <= ?"
        " ORDER BY expires_at, id",
    ),
    (
        "queued_notification_past_stale_days",
        "SELECT id, created_at AS stamp FROM notifications"
        " WHERE status = 'queued' AND created_at < ? ORDER BY created_at, id",
    ),
)


def stale_record_scan(
    conn: sqlite3.Connection, moment: datetime, stale_days: int = 30, limit: int = 5
) -> Record:
    """Operational records a sweep should have moved on, by kind.

    Each check names its own clock: bookings past their end, sessions
    active over 24 hours, faults and queued notifications older than
    ``stale_days``, jobs scheduled before that horizon, issued
    invoices past due and active keys past expiry. Sample ids are
    capped at ``limit``; counts are exact.
    """
    if stale_days not in range(1, 731):
        raise ValidationError("stale days must be 1 to 730", code="bad_stale_days")
    validate_limit(limit, maximum=97)
    horizon = moment - timedelta(days=stale_days)
    thresholds = (
        format_ts(moment),
        format_ts(moment - timedelta(hours=24)),
        format_ts(horizon),
        horizon.date().isoformat(),
        moment.date().isoformat(),
        format_ts(moment),
        format_ts(horizon),
    )
    stale_checks: list[Record] = []
    for (check_name, check_sql), threshold in zip(_STALE_CHECKS, thresholds, strict=True):
        stale_rows = conn.execute(check_sql, (threshold,)).fetchall()
        stale_checks.append(
            {
                "check": check_name,
                "threshold": threshold,
                "stale": len(stale_rows),
                "oldest": stale_rows[0]["stamp"] if stale_rows else None,
                "sample_ids": [int(stale_row["id"]) for stale_row in stale_rows[:limit]],
            }
        )
    stale_total = sum(as_int(check, "stale") for check in stale_checks)
    return {
        "at": format_ts(moment),
        "stale_days": stale_days,
        "checks": stale_checks,
        "checks_with_stale": sum(1 for check in stale_checks if as_int(check, "stale")),
        "stale_total": stale_total,
        "clean": stale_total == 0,
        "sample_limit": limit,
    }


def export_size_estimate(conn: sqlite3.Connection) -> Record:
    """Byte size of the transfer export, split by entity.

    The estimate encodes the real export document exactly as
    ``write_export`` writes it (indent 2, sorted keys), so the total
    is the file size an operator would get; per-entity bytes are the
    compact encoding of that entity's record list. Protected and
    hidden fields never enter the document, so they add no bytes.
    """
    document = export_data(conn)
    document_bytes = len((json.dumps(document, indent=2, sort_keys=True) + "\n").encode())
    export_entities = document["entities"]
    if not isinstance(export_entities, dict):
        raise StateError("export document has no entity map", code="bad_export")
    entity_sizes: list[Record] = []
    for entity in ENTITIES:
        records = export_entities.get(entity.name, [])
        if not isinstance(records, list):
            raise StateError(f"export records for {entity.name} malformed", code="bad_export")
        compact = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
        entity_sizes.append(
            {
                "entity": entity.name,
                "records": len(records),
                "exported_fields": 1 + len(entity.writable_fields()),
                "compact_bytes": len(compact),
                "bytes_per_record": (round_ratio(len(compact), len(records)) if records else 0),
            }
        )
    entity_sizes.sort(key=lambda entry: (-as_int(entry, "compact_bytes"), str(entry["entity"])))
    compact_total = sum(as_int(entry, "compact_bytes") for entry in entity_sizes)
    # Largest-remainder allocation: independently rounded permille
    # shares drift further from 1000 with every entity added, so
    # floor each share and hand the remaining points to the largest
    # fractional parts (ties: larger entity, then name).
    remainders: list[tuple[int, int, str, Record]] = []
    allocated = 0
    for entry in entity_sizes:
        scaled = as_int(entry, "compact_bytes") * 1000
        share, remainder = divmod(scaled, compact_total) if compact_total else (0, 0)
        entry["share_permille"] = share
        allocated += share
        remainders.append(
            (-remainder, -as_int(entry, "compact_bytes"), str(entry["entity"]), entry)
        )
    remainders.sort(key=lambda item: item[:3])
    for _remainder, _bytes, _name, entry in remainders[: 1000 - allocated]:
        entry["share_permille"] = as_int(entry, "share_permille") + 1
    largest = entity_sizes[0] if entity_sizes else None
    return {
        "format": document["format"],
        "format_version": document["format_version"],
        "document_bytes": document_bytes,
        "compact_entity_bytes": compact_total,
        "total_records": sum(as_int(entry, "records") for entry in entity_sizes),
        "entities": entity_sizes,
        "entity_count": len(entity_sizes),
        "largest_entity": largest["entity"] if largest else None,
        "largest_entity_bytes": as_int(largest, "compact_bytes") if largest else 0,
        "basis": "real export document, indent-2 sorted JSON",
    }

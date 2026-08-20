"""Audit quality: retention planning, index coverage, duplicate candidates."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, count_by, permille_of, validate_limit
from voltline.errors import ValidationError
from voltline.specs import ENTITIES
from voltline.store import Record


def audit_retention_plan(conn: sqlite3.Connection, today: date, retain_days: int = 365) -> Record:
    """What archiving audit rows older than the retention window means.

    Read-only: counts rows inside the window, rows past it and rows
    past twice it, with the payload bytes an archive would carry.
    Payloads are measured by length only, never selected or shown.
    """
    if retain_days not in range(30, 3651):
        raise ValidationError("retain days must be 30 to 3650", code="bad_retain_days")
    cutoff = (today - timedelta(days=retain_days)).isoformat()
    deep_cutoff = (today - timedelta(days=retain_days * 2)).isoformat()
    summary = conn.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(recorded_at < ?), 0) AS expired,"
        " COALESCE(SUM(recorded_at < ?), 0) AS deep_expired,"
        " MIN(recorded_at) AS oldest, MAX(recorded_at) AS newest,"
        " COALESCE(SUM(CASE WHEN recorded_at < ? THEN"
        "   LENGTH(COALESCE(before_json, ''))"
        "   + LENGTH(COALESCE(after_json, '')) ELSE 0 END), 0)"
        "   AS archive_payload_bytes"
        " FROM audit_log",
        (cutoff, deep_cutoff, cutoff),
    ).fetchone()
    expired_rows = conn.execute(
        "SELECT entity, action FROM audit_log WHERE recorded_at < ?", (cutoff,)
    ).fetchall()
    total = int(summary["total"])
    expired = int(summary["expired"])
    return {
        "as_of": today.isoformat(),
        "retain_days": retain_days,
        "cutoff": cutoff,
        "deep_cutoff": deep_cutoff,
        "total_rows": total,
        "retained_rows": total - expired,
        "archive_rows": expired,
        "deep_archive_rows": int(summary["deep_expired"]),
        "archive_share_permille": permille_of(expired, total),
        "archive_payload_bytes": int(summary["archive_payload_bytes"]),
        "oldest_recorded_at": summary["oldest"],
        "newest_recorded_at": summary["newest"],
        "archive_by_entity": count_by(row["entity"] for row in expired_rows),
        "archive_by_action": count_by(row["action"] for row in expired_rows),
        "verdict": "archive_due" if expired else "within_retention",
        "basis": "recorded_at before cutoff; payload lengths only",
    }


def index_report(conn: sqlite3.Connection) -> Record:
    """Indexes present versus the indexed fields the specs declare.

    Expected names follow the schema builder's ``idx_<table>_<field>``
    convention for indexed non-unique fields. Unique fields carry
    their own autoindex and are counted separately; audit/schema
    system indexes are listed as system, not as surprises.
    """
    index_rows = conn.execute(
        "SELECT name, tbl_name FROM sqlite_master WHERE type = 'index' ORDER BY name"
    ).fetchall()
    present = {str(index_row["name"]): str(index_row["tbl_name"]) for index_row in index_rows}
    expected: dict[str, str] = {}
    unique_fields = 0
    for entity in ENTITIES:
        for field in entity.fields:
            if field.unique:
                unique_fields += 1
            elif field.indexed:
                expected[f"idx_{entity.table}_{field.name}"] = entity.table
    missing = sorted(name for name in expected if name not in present)
    system = sorted(name for name in present if name.startswith(("idx_audit_", "sqlite_autoindex")))
    unexpected = sorted(name for name in present if name not in expected and name not in system)
    by_table = count_by(present.values())
    return {
        "indexes_present": len(present),
        "expected_declared_indexes": len(expected),
        "declared_present": len(expected) - len(missing),
        "missing_indexes": missing,
        "unique_fields_with_autoindex": unique_fields,
        "system_indexes": system,
        "unexpected_indexes": unexpected,
        "indexes_by_table": by_table,
        "tables_with_indexes": len(by_table),
        "sound": not missing,
        "basis": "idx_<table>_<field> for indexed non-unique spec fields",
    }


_CANDIDATE_KEYS = (
    (
        "customer",
        "lower(email)",
        "SELECT lower(email) AS candidate_key, GROUP_CONCAT(id) AS ids,"
        " COUNT(*) AS n FROM customers GROUP BY lower(email) HAVING COUNT(*) > 1",
    ),
    (
        "site",
        "lower(name)+lower(city)",
        "SELECT lower(name) || '|' || lower(coalesce(city, ''))"
        " AS candidate_key, GROUP_CONCAT(id) AS ids, COUNT(*) AS n"
        " FROM sites GROUP BY lower(name), lower(coalesce(city, ''))"
        " HAVING n > 1",
    ),
    (
        "charge_point",
        "lower(serial)",
        "SELECT lower(serial) AS candidate_key, GROUP_CONCAT(id) AS ids,"
        " COUNT(*) AS n FROM charge_points GROUP BY lower(serial) HAVING n > 1",
    ),
    (
        "vehicle",
        "lower(plate)",
        "SELECT lower(plate) AS candidate_key, GROUP_CONCAT(id) AS ids,"
        " COUNT(*) AS n FROM vehicles GROUP BY lower(plate) HAVING COUNT(*) > 1",
    ),
    (
        "tariff",
        "lower(name)",
        "SELECT lower(name) AS candidate_key, GROUP_CONCAT(id) AS ids,"
        " COUNT(*) AS n FROM tariffs GROUP BY lower(name) HAVING COUNT(*) > 1",
    ),
    (
        "roaming_partner",
        "lower(name)",
        "SELECT lower(name) AS candidate_key, GROUP_CONCAT(id) AS ids,"
        " COUNT(*) AS n FROM roaming_partners GROUP BY lower(name) HAVING n > 1",
    ),
    (
        "connector",
        "charge_point_id+lower(label)",
        "SELECT charge_point_id || '|' || lower(label) AS candidate_key,"
        " GROUP_CONCAT(id) AS ids, COUNT(*) AS n FROM connectors"
        " GROUP BY charge_point_id, lower(label) HAVING n > 1",
    ),
)


def duplicate_candidates(conn: sqlite3.Connection, limit: int = 20) -> Record:
    """Likely duplicate records under case-insensitive natural keys.

    Unique constraints are case-sensitive, so ``Ada@x`` and ``ada@x``
    can coexist; this scan groups the natural keys operators actually
    recognise, case-folded, and lists the record ids in each group.
    Candidates are for review, never merged automatically.
    """
    validate_limit(limit, maximum=131)
    groups: list[Record] = []
    for entity_name, key_label, candidate_sql in _CANDIDATE_KEYS:
        for candidate_row in conn.execute(candidate_sql).fetchall():
            member_ids = [int(part) for part in str(candidate_row["ids"]).split(",")]
            groups.append(
                {
                    "entity": entity_name,
                    "key": key_label,
                    "candidate_key": candidate_row["candidate_key"],
                    "records": int(candidate_row["n"]),
                    "record_ids": sorted(member_ids),
                }
            )
    groups.sort(
        key=lambda entry: (
            -as_int(entry, "records"),
            str(entry["entity"]),
            str(entry["candidate_key"]),
        )
    )
    return {
        "candidate_groups": groups[:limit],
        "group_count": len(groups),
        "records_involved": sum(as_int(entry, "records") for entry in groups),
        "entities_checked": len(_CANDIDATE_KEYS),
        "clean": not groups,
        "limit": limit,
        "truncated": len(groups) > limit,
        "basis": "case-insensitive natural keys; review, never auto-merge",
    }

"""Platform read models: data quality, schema shape, transfer manifest."""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int
from voltline.money import round_ratio
from voltline.queries import counts_by_entity
from voltline.schema import SCHEMA_VERSION
from voltline.specs import ENTITIES
from voltline.store import Record, schema_version
from voltline.transfer import FORMAT, FORMAT_VERSION

_QUALITY_CHECKS = (
    ("site_missing_city", "site_total", "site_missing_city"),
    ("site_missing_contact", "site_total", "site_missing_contact"),
    ("charge_point_missing_firmware", "cp_total", "cp_missing_firmware"),
    ("charge_point_missing_vendor", "cp_total", "cp_missing_vendor"),
    ("charge_point_missing_heartbeat", "cp_total", "cp_missing_heartbeat"),
    ("charge_point_missing_installed_on", "cp_total", "cp_missing_installed"),
    ("connector_missing_cable_length", "connector_total", "connector_no_cable"),
    ("customer_missing_joined_on", "customer_total", "customer_no_joined"),
    ("customer_missing_phone", "customer_total", "customer_no_phone"),
    ("vehicle_missing_standard", "vehicle_total", "vehicle_no_standard"),
    ("vehicle_missing_battery", "vehicle_total", "vehicle_no_battery"),
    ("tariff_without_bands", "tariff_total", "tariff_no_bands"),
    ("partner_missing_contact", "partner_total", "partner_no_contact"),
    ("completed_session_missing_end", "session_total", "session_no_end"),
    ("open_invoice_missing_due_on", "invoice_total", "invoice_no_due"),
)


def data_quality_scorecard(conn: sqlite3.Connection) -> Record:
    """Completeness of optional-but-operationally-important fields.

    Each check is missing over total for its entity; the overall
    score weights every check by its row count. Structural integrity
    (foreign keys, required fields) is the schema's job, not this
    report's: this is about fields operators forgot to fill in.
    """
    row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM sites) AS site_total,"
        " (SELECT COUNT(*) FROM sites WHERE city IS NULL) AS site_missing_city,"
        " (SELECT COUNT(*) FROM sites WHERE contact_email IS NULL)"
        "   AS site_missing_contact,"
        " (SELECT COUNT(*) FROM charge_points) AS cp_total,"
        " (SELECT COUNT(*) FROM charge_points WHERE firmware_version IS NULL)"
        "   AS cp_missing_firmware,"
        " (SELECT COUNT(*) FROM charge_points WHERE vendor IS NULL)"
        "   AS cp_missing_vendor,"
        " (SELECT COUNT(*) FROM charge_points WHERE last_heartbeat_at IS NULL)"
        "   AS cp_missing_heartbeat,"
        " (SELECT COUNT(*) FROM charge_points WHERE installed_on IS NULL)"
        "   AS cp_missing_installed,"
        " (SELECT COUNT(*) FROM connectors) AS connector_total,"
        " (SELECT COUNT(*) FROM connectors WHERE cable_length_m IS NULL)"
        "   AS connector_no_cable,"
        " (SELECT COUNT(*) FROM customers) AS customer_total,"
        " (SELECT COUNT(*) FROM customers WHERE joined_on IS NULL)"
        "   AS customer_no_joined,"
        " (SELECT COUNT(*) FROM customers WHERE phone IS NULL)"
        "   AS customer_no_phone,"
        " (SELECT COUNT(*) FROM vehicles) AS vehicle_total,"
        " (SELECT COUNT(*) FROM vehicles WHERE connector_standard IS NULL)"
        "   AS vehicle_no_standard,"
        " (SELECT COUNT(*) FROM vehicles WHERE battery_capacity_kwh IS NULL)"
        "   AS vehicle_no_battery,"
        " (SELECT COUNT(*) FROM tariffs) AS tariff_total,"
        " (SELECT COUNT(*) FROM tariffs t WHERE NOT EXISTS"
        "   (SELECT 1 FROM tariff_bands b WHERE b.tariff_id = t.id))"
        "   AS tariff_no_bands,"
        " (SELECT COUNT(*) FROM roaming_partners) AS partner_total,"
        " (SELECT COUNT(*) FROM roaming_partners WHERE contact_email IS NULL)"
        "   AS partner_no_contact,"
        " (SELECT COUNT(*) FROM sessions WHERE status = 'completed')"
        "   AS session_total,"
        " (SELECT COUNT(*) FROM sessions WHERE status = 'completed'"
        "   AND ended_at IS NULL) AS session_no_end,"
        " (SELECT COUNT(*) FROM invoices"
        "   WHERE status IN ('issued', 'overdue')) AS invoice_total,"
        " (SELECT COUNT(*) FROM invoices WHERE due_on IS NULL"
        "   AND status IN ('issued', 'overdue')) AS invoice_no_due").fetchone()
    checks: list[Record] = []
    present_total = 0
    row_total = 0
    for name, total_key, missing_key in _QUALITY_CHECKS:
        total = int(row[total_key])
        missing = int(row[missing_key])
        present_total += total - missing
        row_total += total
        checks.append({
            "check": name, "total": total, "missing": missing,
            "present": total - missing,
            "completeness_permille": (round_ratio((total - missing) * 1000, total)
                                      if total else 1000)})
    worst = sorted((check for check in checks if as_int(check, "total")),
                   key=lambda check: (as_int(check, "completeness_permille"),
                                      -as_int(check, "missing"),
                                      str(check["check"])))[:5]
    return {
        "checks": checks, "total_checks": len(checks),
        "checks_with_missing": sum(1 for check in checks
                                   if as_int(check, "missing")),
        "overall_completeness_permille": (
            round_ratio(present_total * 1000, row_total) if row_total else 1000),
        "worst_checks": worst,
    }

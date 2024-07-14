"""Split reports: people records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import band_report, label_report
from voltline.store import Record


def vehicle_connector_standard_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by connector standard across the estate.

    battery capacity kwh totals grouped by connector standard;
    Empty connector standard slices stay at zero in this split
    for vehicle records grouped by connector standard.
    """
    return band_report(conn, "SELECT zvcs25.connector_standard AS connector_standard, COUNT(*) "
        "AS records, COALESCE(SUM(zvcs25.battery_capacity_kwh), 0) AS "
        "total_battery_capacity_kwh, COUNT(DISTINCT zvcs25.customer_id) AS "
        "distinct_customers FROM vehicles zvcs25 GROUP BY connector_standard ORDER BY "
        "records DESC, connector_standard",
        (), rows_key='vehicle_connector_standard_rows',
        labels=('ccs', 'chademo', 'type2', 'type1', 'nacs', 'gbt'),
        ints=('records', 'total_battery_capacity_kwh', 'distinct_customers'),
        key="connector_standard", totals=('records', 'total_battery_capacity_kwh'))

def vehicle_make_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by make across the estate.

    battery capacity kwh totals grouped by make;
    Empty make slices stay at zero in this split
    for vehicle records grouped by make.
    """
    return label_report(conn, "SELECT zvm11.make AS make, COUNT(*) AS records, "
        "COALESCE(SUM(zvm11.battery_capacity_kwh), 0) AS total_battery_capacity_kwh, "
        "COUNT(DISTINCT zvm11.customer_id) AS distinct_customers FROM vehicles zvm11 GROUP "
        "BY make ORDER BY records DESC, make",
        (), rows_key='vehicle_make_rows',
        strs=("make",),
        ints=('records', 'total_battery_capacity_kwh', 'distinct_customers'),
        totals=('records', 'total_battery_capacity_kwh'))

def vehicle_battery_capacity_kwh_band_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by battery capacity kwh band across the estate.

    battery capacity kwh totals grouped by battery capacity kwh band;
    Empty battery capacity kwh band slices stay at zero in this split
    for vehicle records grouped by battery capacity kwh band.
    """
    return band_report(conn, "SELECT CASE WHEN zvbckb32.battery_capacity_kwh < 60 THEN "
        "'under_60kwh' WHEN zvbckb32.battery_capacity_kwh < 85 THEN '60_to_84kwh' ELSE "
        "'85_plus_kwh' END AS battery_capacity_kwh_band, COUNT(*) AS records, "
        "COALESCE(SUM(zvbckb32.battery_capacity_kwh), 0) AS total_battery_capacity_kwh, "
        "COUNT(DISTINCT zvbckb32.customer_id) AS distinct_customers FROM vehicles zvbckb32 "
        "GROUP BY battery_capacity_kwh_band ORDER BY records DESC, "
        "battery_capacity_kwh_band",
        (), rows_key='vehicle_battery_capacity_kwh_band_rows',
        labels=('under_60kwh', '60_to_84kwh', '85_plus_kwh'),
        ints=('records', 'total_battery_capacity_kwh', 'distinct_customers'),
        key="battery_capacity_kwh_band", totals=('records', 'total_battery_capacity_kwh'))

def vehicle_max_charge_kw_band_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by max charge kw band across the estate.

    battery capacity kwh totals grouped by max charge kw band;
    Empty max charge kw band slices stay at zero in this split
    for vehicle records grouped by max charge kw band.
    """
    return band_report(conn, "SELECT CASE WHEN zvmckb25.max_charge_kw < 100 THEN 'under_100kw' "
        "WHEN zvmckb25.max_charge_kw < 200 THEN '100_to_199kw' ELSE '200_plus_kw' END AS "
        "max_charge_kw_band, COUNT(*) AS records, "
        "COALESCE(SUM(zvmckb25.battery_capacity_kwh), 0) AS total_battery_capacity_kwh, "
        "COUNT(DISTINCT zvmckb25.customer_id) AS distinct_customers FROM vehicles zvmckb25 "
        "GROUP BY max_charge_kw_band ORDER BY records DESC, max_charge_kw_band",
        (), rows_key='vehicle_max_charge_kw_band_rows',
        labels=('under_100kw', '100_to_199kw', '200_plus_kw'),
        ints=('records', 'total_battery_capacity_kwh', 'distinct_customers'),
        key="max_charge_kw_band", totals=('records', 'total_battery_capacity_kwh'))

def vehicle_customer_status_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by customer status across the estate.

    battery capacity kwh totals grouped by customer status;
    Empty customer status slices stay at zero in this split
    for vehicle records grouped by customer status.
    """
    return band_report(conn, "SELECT pvcs22.status AS customer_status, COUNT(*) AS records, "
        "COALESCE(SUM(zvcs22.battery_capacity_kwh), 0) AS total_battery_capacity_kwh, "
        "COUNT(DISTINCT zvcs22.customer_id) AS distinct_customers FROM vehicles zvcs22 JOIN "
        "customers pvcs22 ON pvcs22.id = zvcs22.customer_id GROUP BY customer_status ORDER "
        "BY records DESC, customer_status",
        (), rows_key='vehicle_customer_status_rows',
        labels=('active', 'suspended', 'closed'),
        ints=('records', 'total_battery_capacity_kwh', 'distinct_customers'),
        key="customer_status", totals=('records', 'total_battery_capacity_kwh'))

def notification_status_split(conn: sqlite3.Connection) -> Record:
    """Notification records by status across the estate.

    Record counts grouped by status;
    Empty status slices stay at zero in this split
    for notification records grouped by status.
    """
    return band_report(conn, "SELECT zns18.status AS status, COUNT(*) AS records, "
        "COUNT(DISTINCT zns18.customer_id) AS distinct_customers FROM notifications zns18 "
        "GROUP BY status ORDER BY records DESC, status",
        (), rows_key='notification_status_rows',
        labels=('queued', 'sent', 'failed'),
        ints=('records', 'distinct_customers'), key="status", totals=('records',))


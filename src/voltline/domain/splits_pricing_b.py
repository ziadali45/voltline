"""Split reports: pricing records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import band_report, label_report
from voltline.store import Record


def tariff_band_tariff_status_split(conn: sqlite3.Connection) -> Record:
    """Tariff Band records by tariff status across the estate.

    rate cents per kwh totals grouped by tariff status;
    Empty tariff status slices stay at zero in this split
    for tariff band records grouped by tariff status.
    """
    return band_report(conn, "SELECT ptbts24.status AS tariff_status, COUNT(*) AS records, "
        "COALESCE(SUM(ztbts24.rate_cents_per_kwh), 0) AS total_rate_cents_per_kwh, "
        "COUNT(DISTINCT ztbts24.tariff_id) AS distinct_tariffs FROM tariff_bands ztbts24 "
        "JOIN tariffs ptbts24 ON ptbts24.id = ztbts24.tariff_id GROUP BY tariff_status "
        "ORDER BY records DESC, tariff_status",
        (), rows_key='tariff_band_tariff_status_rows',
        labels=('draft', 'active', 'retired'),
        ints=('records', 'total_rate_cents_per_kwh', 'distinct_tariffs'),
        key="tariff_status", totals=('records', 'total_rate_cents_per_kwh'))

def roaming_partner_status_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by status across the estate.

    commission bps totals grouped by status;
    Empty status slices stay at zero in this split
    for roaming partner records grouped by status.
    """
    return band_report(conn, "SELECT zrps21.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zrps21.commission_bps), 0) AS total_commission_bps FROM "
        "roaming_partners zrps21 GROUP BY status ORDER BY records DESC, status",
        (), rows_key='roaming_partner_status_rows',
        labels=('active', 'suspended', 'terminated'),
        ints=('records', 'total_commission_bps'),
        key="status", totals=('records', 'total_commission_bps'))

def roaming_partner_settlement_currency_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by settlement currency across the estate.

    commission bps totals grouped by settlement currency;
    active/suspended counts and empty settlement currency slices
    for roaming partner records grouped by settlement currency.
    """
    return label_report(conn, "SELECT zrpsc34.settlement_currency AS settlement_currency, "
        "COUNT(*) AS records, COALESCE(SUM(zrpsc34.commission_bps), 0) AS "
        "total_commission_bps, COALESCE(SUM(zrpsc34.status = 'active'), 0) AS "
        "active_records, COALESCE(SUM(zrpsc34.status = 'suspended'), 0) AS "
        "suspended_records FROM roaming_partners zrpsc34 GROUP BY settlement_currency ORDER "
        "BY records DESC, settlement_currency",
        (), rows_key='roaming_partner_settlement_currency_rows',
        strs=("settlement_currency",),
        ints=('records', 'total_commission_bps', 'active_records', 'suspended_records'),
        totals=('records', 'total_commission_bps'))


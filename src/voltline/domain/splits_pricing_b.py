"""Split reports: pricing records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report, label_report
from voltline.store import Record
from voltline.timeutil import period_bounds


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

def roaming_partner_commission_bps_band_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by commission bps band across the estate.

    commission bps totals grouped by commission bps band;
    active/suspended counts and empty commission bps band slices
    for roaming partner records grouped by commission bps band.
    """
    return band_report(conn, "SELECT CASE WHEN zrpcbb34.commission_bps < 500 THEN "
        "'under_500bps' WHEN zrpcbb34.commission_bps < 1000 THEN '500_to_999bps' ELSE "
        "'1000_plus_bps' END AS commission_bps_band, COUNT(*) AS records, "
        "COALESCE(SUM(zrpcbb34.commission_bps), 0) AS total_commission_bps, "
        "COALESCE(SUM(zrpcbb34.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zrpcbb34.status = 'suspended'), 0) AS suspended_records FROM "
        "roaming_partners zrpcbb34 GROUP BY commission_bps_band ORDER BY records DESC, "
        "commission_bps_band",
        (), rows_key='roaming_partner_commission_bps_band_rows',
        labels=('under_500bps', '500_to_999bps', '1000_plus_bps'),
        ints=('records', 'total_commission_bps', 'active_records', 'suspended_records'),
        key="commission_bps_band", totals=('records', 'total_commission_bps'))

def settlement_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by status in a period.

    Record counts grouped by status;
    Empty status slices stay at zero in this split
    for settlement records grouped by status.
    """
    return band_report(conn, "SELECT zss16.status AS status, COUNT(*) AS records, "
        "COUNT(DISTINCT zss16.roaming_partner_id) AS distinct_roaming_partners FROM "
        "settlements zss16 WHERE zss16.period_start >= ? AND zss16.period_start < ? GROUP "
        "BY status ORDER BY records DESC, status",
        period_bounds(start, end), rows_key='settlement_status_rows',
        labels=('draft', 'issued', 'paid', 'disputed', 'cancelled'), period=(start, end),
        ints=('records', 'distinct_roaming_partners'), key="status", totals=('records',))

def settlement_roaming_partner_status_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Settlement records by roaming partner status in a period.

    Record counts grouped by roaming partner status;
    draft/issued counts and empty roaming partner status slices
    for settlement records grouped by roaming partner status.
    """
    return band_report(conn, "SELECT psrps32.status AS roaming_partner_status, COUNT(*) AS "
        "records, COUNT(DISTINCT zsrps32.roaming_partner_id) AS distinct_roaming_partners, "
        "COALESCE(SUM(zsrps32.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zsrps32.status = 'issued'), 0) AS issued_records FROM settlements "
        "zsrps32 JOIN roaming_partners psrps32 ON psrps32.id = zsrps32.roaming_partner_id "
        "WHERE zsrps32.period_start >= ? AND zsrps32.period_start < ? GROUP BY "
        "roaming_partner_status ORDER BY records DESC, roaming_partner_status",
        period_bounds(start, end), rows_key='settlement_roaming_partner_status_rows',
        labels=('active', 'suspended', 'terminated'), period=(start, end),
        ints=('records', 'distinct_roaming_partners', 'draft_records', 'issued_records'),
        key="roaming_partner_status", totals=('records',))


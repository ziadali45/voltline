"""Split reports: service records by status, band and label.

Each report seeds every declared slice at zero and carries
record share, value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report, label_report
from voltline.store import Record
from voltline.timeutil import period_bounds


def service_contract_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by status in a period.

    The status split shows where service contract volume
    and value concentrate, with empty status slices kept at
    zero so a missing slice reads as absence, not as no data.
    """
    return band_report(conn,
        "SELECT zscs22.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zscs22.monthly_fee_cents), 0) AS total_monthly_fee_cents, "
        "COUNT(DISTINCT zscs22.site_id) AS distinct_sites FROM service_contracts zscs22 "
        "WHERE zscs22.starts_on >= ? AND zscs22.starts_on < ? GROUP BY status ORDER BY "
        "records DESC, status",
        period_bounds(start, end), rows_key='service_contract_status_rows',
        key="status", labels=('draft', 'active', 'suspended', 'expired', 'terminated'),
        ints=('records', 'total_monthly_fee_cents', 'distinct_sites'),
        derived=(('record_share_permille', 'share', 'records', 'records'),
            ('average_monthly_fee_cents_milli', 'avg_milli',
                'total_monthly_fee_cents', 'records')),
        totals=('records', 'total_monthly_fee_cents'), period=(start, end))

def service_contract_tier_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by tier in a period.

    The tier split shows where service contract volume
    and value concentrate, with empty tier slices kept at
    zero so a missing slice reads as absence, not as no data.
    """
    return band_report(conn,
        "SELECT zsct20.tier AS tier, COUNT(*) AS records, "
        "COALESCE(SUM(zsct20.monthly_fee_cents), 0) AS total_monthly_fee_cents, "
        "COUNT(DISTINCT zsct20.site_id) AS distinct_sites, COALESCE(SUM(zsct20.status = "
        "'draft'), 0) AS draft_records, COALESCE(SUM(zsct20.status = 'active'), 0) AS "
        "active_records FROM service_contracts zsct20 WHERE zsct20.starts_on >= ? AND "
        "zsct20.starts_on < ? GROUP BY tier ORDER BY records DESC, tier",
        period_bounds(start, end), rows_key='service_contract_tier_rows',
        key="tier", labels=('basic', 'standard', 'premium', 'critical'),
        ints=('records', 'total_monthly_fee_cents', 'distinct_sites', 'draft_records',
            'active_records'),
        derived=(('record_share_permille', 'share', 'records', 'records'),
            ('average_monthly_fee_cents_milli', 'avg_milli',
                'total_monthly_fee_cents', 'records'),
            ('draft_permille', 'permille', 'draft_records', 'records')),
        totals=('records', 'total_monthly_fee_cents'), period=(start, end))

def service_contract_vendor_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by vendor in a period.

    The vendor split shows where service contract volume
    and value concentrate, with empty vendor slices kept at
    zero so a missing slice reads as absence, not as no data.
    """
    return label_report(conn,
        "SELECT zscv22.vendor AS vendor, COUNT(*) AS records, "
        "COALESCE(SUM(zscv22.monthly_fee_cents), 0) AS total_monthly_fee_cents, "
        "COUNT(DISTINCT zscv22.site_id) AS distinct_sites, COALESCE(SUM(zscv22.status = "
        "'draft'), 0) AS draft_records, COALESCE(SUM(zscv22.status = 'active'), 0) AS "
        "active_records FROM service_contracts zscv22 WHERE zscv22.starts_on >= ? AND "
        "zscv22.starts_on < ? GROUP BY vendor ORDER BY records DESC, vendor",
        period_bounds(start, end), rows_key='service_contract_vendor_rows',
        strs=("vendor",),
        ints=('records', 'total_monthly_fee_cents', 'distinct_sites', 'draft_records',
            'active_records'),
        derived=(('record_share_permille', 'share', 'records', 'records'),
            ('average_monthly_fee_cents_milli', 'avg_milli',
                'total_monthly_fee_cents', 'records'),
            ('draft_permille', 'permille', 'draft_records', 'records')),
        totals=('records', 'total_monthly_fee_cents'), period=(start, end))

def service_contract_monthly_fee_cents_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by monthly fee cents band in a period.

    The monthly fee cents band split shows where service contract volume
    and value concentrate, with empty monthly fee cents band slices kept at
    zero so a missing slice reads as absence, not as no data.
    """
    return band_report(conn,
        "SELECT CASE WHEN zscmfcb38.monthly_fee_cents < 30000 THEN 'under_30000c' WHEN "
        "zscmfcb38.monthly_fee_cents < 60000 THEN '30000_to_59999c' ELSE '60000_plus_c' END "
        "AS monthly_fee_cents_band, COUNT(*) AS records, "
        "COALESCE(SUM(zscmfcb38.monthly_fee_cents), 0) AS total_monthly_fee_cents, "
        "COUNT(DISTINCT zscmfcb38.site_id) AS distinct_sites, COALESCE(SUM(zscmfcb38.status "
        "= 'draft'), 0) AS draft_records, COALESCE(SUM(zscmfcb38.status = 'active'), 0) AS "
        "active_records FROM service_contracts zscmfcb38 WHERE zscmfcb38.starts_on >= ? AND "
        "zscmfcb38.starts_on < ? GROUP BY monthly_fee_cents_band ORDER BY records DESC, "
        "monthly_fee_cents_band",
        period_bounds(start, end), rows_key='service_contract_monthly_fee_cents_band_rows',
        key="monthly_fee_cents_band",
        labels=('under_30000c', '30000_to_59999c', '60000_plus_c'),
        ints=('records', 'total_monthly_fee_cents', 'distinct_sites', 'draft_records',
            'active_records'),
        derived=(('record_share_permille', 'share', 'records', 'records'),
            ('average_monthly_fee_cents_milli', 'avg_milli',
                'total_monthly_fee_cents', 'records'),
            ('draft_permille', 'permille', 'draft_records', 'records')),
        totals=('records', 'total_monthly_fee_cents'), period=(start, end))

def service_contract_response_hours_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by response hours band in a period.

    The response hours band split shows where service contract volume
    and value concentrate, with empty response hours band slices kept at
    zero so a missing slice reads as absence, not as no data.
    """
    return band_report(conn,
        "SELECT CASE WHEN zscrhb35.response_hours < 12 THEN 'under_12h' WHEN "
        "zscrhb35.response_hours < 48 THEN '12_to_47h' ELSE '48_plus_h' END AS "
        "response_hours_band, COUNT(*) AS records, "
        "COALESCE(SUM(zscrhb35.monthly_fee_cents), 0) AS total_monthly_fee_cents, "
        "COUNT(DISTINCT zscrhb35.site_id) AS distinct_sites, COALESCE(SUM(zscrhb35.status = "
        "'draft'), 0) AS draft_records, COALESCE(SUM(zscrhb35.status = 'active'), 0) AS "
        "active_records FROM service_contracts zscrhb35 WHERE zscrhb35.starts_on >= ? AND "
        "zscrhb35.starts_on < ? GROUP BY response_hours_band ORDER BY records DESC, "
        "response_hours_band",
        period_bounds(start, end), rows_key='service_contract_response_hours_band_rows',
        key="response_hours_band", labels=('under_12h', '12_to_47h', '48_plus_h'),
        ints=('records', 'total_monthly_fee_cents', 'distinct_sites', 'draft_records',
            'active_records'),
        derived=(('record_share_permille', 'share', 'records', 'records'),
            ('average_monthly_fee_cents_milli', 'avg_milli',
                'total_monthly_fee_cents', 'records'),
            ('draft_permille', 'permille', 'draft_records', 'records')),
        totals=('records', 'total_monthly_fee_cents'), period=(start, end))

def service_contract_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by site status in a period.

    The site status split shows where service contract volume
    and value concentrate, with empty site status slices kept at
    zero so a missing slice reads as absence, not as no data.
    """
    return band_report(conn,
        "SELECT pscss27.status AS site_status, COUNT(*) AS records, "
        "COALESCE(SUM(zscss27.monthly_fee_cents), 0) AS total_monthly_fee_cents, "
        "COUNT(DISTINCT zscss27.site_id) AS distinct_sites, COALESCE(SUM(zscss27.status = "
        "'draft'), 0) AS draft_records, COALESCE(SUM(zscss27.status = 'active'), 0) AS "
        "active_records FROM service_contracts zscss27 JOIN sites pscss27 ON pscss27.id = "
        "zscss27.site_id WHERE zscss27.starts_on >= ? AND zscss27.starts_on < ? GROUP BY "
        "site_status ORDER BY records DESC, site_status",
        period_bounds(start, end), rows_key='service_contract_site_status_rows',
        key="site_status", labels=('planned', 'active', 'maintenance', 'decommissioned'),
        ints=('records', 'total_monthly_fee_cents', 'distinct_sites', 'draft_records',
            'active_records'),
        derived=(('record_share_permille', 'share', 'records', 'records'),
            ('average_monthly_fee_cents_milli', 'avg_milli',
                'total_monthly_fee_cents', 'records'),
            ('draft_permille', 'permille', 'draft_records', 'records')),
        totals=('records', 'total_monthly_fee_cents'), period=(start, end))


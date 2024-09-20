"""Split reports: service records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def service_contract_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by status in a period."""
    return split_report(conn, 'service_contract', rows_key='service_contract_status_rows',
        key='status', group=('column', 'status'),
        labels=('draft', 'active', 'suspended', 'expired', 'terminated'), period=(start, end))


def service_contract_tier_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by tier in a period."""
    return split_report(conn, 'service_contract', rows_key='service_contract_tier_rows',
        key='tier', group=('column', 'tier'),
        labels=('basic', 'standard', 'premium', 'critical'), period=(start, end))


def service_contract_vendor_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by vendor in a period."""
    return split_report(conn, 'service_contract', rows_key='service_contract_vendor_rows',
        key='vendor', group=('column', 'vendor'),
        period=(start, end))


def service_contract_monthly_fee_cents_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by monthly fee cents band in a period."""
    return split_report(conn, 'service_contract',
        rows_key='service_contract_monthly_fee_cents_band_rows',
        key='monthly_fee_cents_band',
        group=('band', 'monthly_fee_cents',
               ((30000, 'under_30000c'), (60000, '30000_to_59999c')), '60000_plus_c'),
        period=(start, end))


def service_contract_response_hours_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by response hours band in a period."""
    return split_report(conn, 'service_contract',
        rows_key='service_contract_response_hours_band_rows',
        key='response_hours_band',
        group=('band', 'response_hours',
               ((12, 'under_12h'), (48, '12_to_47h')), '48_plus_h'),
        period=(start, end))


def service_contract_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by site status in a period."""
    return split_report(conn, 'service_contract', rows_key='service_contract_site_status_rows',
        key='site_status', group=('joined', 'site', 'status'),
        labels=('planned', 'active', 'maintenance', 'decommissioned'), period=(start, end))

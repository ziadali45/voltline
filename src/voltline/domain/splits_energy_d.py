"""Split reports: energy records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def renewable_certificate_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by status in a period."""
    return split_report(conn, 'renewable_certificate', rows_key='renewable_certificate_status_rows',
        key='status', group=('column', 'status'),
        labels=('issued', 'retired', 'transferred', 'expired'),
        measures=(('sum', 'energy_mwh', 'total_energy_mwh'),
            ('distinct', 'site_id', 'distinct_sites')),
        totals=('records', 'total_energy_mwh'), date_column='period_start', period=(start, end))


def renewable_certificate_source_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by source in a period."""
    return split_report(conn, 'renewable_certificate', rows_key='renewable_certificate_source_rows',
        key='source', group=('column', 'source'),
        labels=('solar', 'wind', 'hydro', 'geothermal'),
        measures=(('sum', 'energy_mwh', 'total_energy_mwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'issued', 'issued_records'),
            ('count_if', 'status', 'retired', 'retired_records')),
        totals=('records', 'total_energy_mwh'), date_column='period_start', period=(start, end))


def renewable_certificate_registry_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by registry in a period."""
    return split_report(conn, 'renewable_certificate',
        rows_key='renewable_certificate_registry_rows',
        key='registry', group=('column', 'registry'),
        measures=(('sum', 'energy_mwh', 'total_energy_mwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'issued', 'issued_records'),
            ('count_if', 'status', 'retired', 'retired_records')),
        totals=('records', 'total_energy_mwh'), date_column='period_start', period=(start, end))


def renewable_certificate_energy_mwh_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by energy mwh band in a period."""
    return split_report(conn, 'renewable_certificate',
        rows_key='renewable_certificate_energy_mwh_band_rows',
        key='energy_mwh_band',
        group=('band', 'energy_mwh',
               ((100000000, 'under_100kwh'), (500000000, '100_to_499kwh')), '500_plus_kwh'),
        measures=(('sum', 'energy_mwh', 'total_energy_mwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'issued', 'issued_records'),
            ('count_if', 'status', 'retired', 'retired_records')),
        totals=('records', 'total_energy_mwh'), date_column='period_start', period=(start, end))


def renewable_certificate_site_status_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by site status in a period."""
    return split_report(conn, 'renewable_certificate',
        rows_key='renewable_certificate_site_status_rows',
        key='site_status', group=('joined', 'site', 'status'),
        labels=('planned', 'active', 'maintenance', 'decommissioned'),
        measures=(('sum', 'energy_mwh', 'total_energy_mwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'issued', 'issued_records'),
            ('count_if', 'status', 'retired', 'retired_records')),
        totals=('records', 'total_energy_mwh'), date_column='period_start', period=(start, end))


def renewable_certificate_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by month in a period."""
    return split_report(conn, 'renewable_certificate', rows_key='renewable_certificate_month_rows',
        key='month', group=('month', 'period_start'),
        measures=(('sum', 'energy_mwh', 'total_energy_mwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'issued', 'issued_records'),
            ('count_if', 'status', 'retired', 'retired_records')),
        totals=('records', 'total_energy_mwh'), date_column='period_start', period=(start, end))

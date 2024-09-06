"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

import sqlite3

from voltline.domain.split import split_report
from voltline.store import Record


def tariff_status_split(conn: sqlite3.Connection) -> Record:
    """Tariff records by status across the estate."""
    return split_report(conn, 'tariff', rows_key='tariff_status_rows',
        key='status', group=('column', 'status'),
        labels=('draft', 'active', 'retired'),
        measures=(('sum', 'energy_rate_cents_per_kwh', 'total_energy_rate_cents_per_kwh'),),
        totals=('records', 'total_energy_rate_cents_per_kwh'))


def tariff_currency_split(conn: sqlite3.Connection) -> Record:
    """Tariff records by currency across the estate."""
    return split_report(conn, 'tariff', rows_key='tariff_currency_rows',
        key='currency', group=('column', 'currency'),
        measures=(('sum', 'energy_rate_cents_per_kwh', 'total_energy_rate_cents_per_kwh'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_energy_rate_cents_per_kwh'))


def tariff_energy_rate_cents_per_kwh_band_split(conn: sqlite3.Connection) -> Record:
    """Tariff records by energy rate cents per kwh band across the estate."""
    return split_report(conn, 'tariff', rows_key='tariff_energy_rate_cents_per_kwh_band_rows',
        key='energy_rate_cents_per_kwh_band',
        group=('band', 'energy_rate_cents_per_kwh',
               ((40, 'under_40c'), (70, '40_to_69c')), '70_plus_c'),
        measures=(('sum', 'energy_rate_cents_per_kwh', 'total_energy_rate_cents_per_kwh'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_energy_rate_cents_per_kwh'))


def tariff_session_fee_cents_band_split(conn: sqlite3.Connection) -> Record:
    """Tariff records by session fee cents band across the estate."""
    return split_report(conn, 'tariff', rows_key='tariff_session_fee_cents_band_rows',
        key='session_fee_cents_band',
        group=('band', 'session_fee_cents',
               ((50, 'under_50c'), (100, '50_to_99c')), '100_plus_c'),
        measures=(('sum', 'energy_rate_cents_per_kwh', 'total_energy_rate_cents_per_kwh'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_energy_rate_cents_per_kwh'))


def tariff_band_rate_cents_per_kwh_band_split(conn: sqlite3.Connection) -> Record:
    """Tariff Band records by rate cents per kwh band across the estate."""
    return split_report(conn, 'tariff_band', rows_key='tariff_band_rate_cents_per_kwh_band_rows',
        key='rate_cents_per_kwh_band',
        group=('band', 'rate_cents_per_kwh',
               ((30, 'under_30c'), (60, '30_to_59c')), '60_plus_c'),
        measures=(('sum', 'rate_cents_per_kwh', 'total_rate_cents_per_kwh'),
            ('distinct', 'tariff_id', 'distinct_tariffs'),),
        totals=('records', 'total_rate_cents_per_kwh'))


def tariff_band_start_minute_band_split(conn: sqlite3.Connection) -> Record:
    """Tariff Band records by start minute band across the estate."""
    return split_report(conn, 'tariff_band', rows_key='tariff_band_start_minute_band_rows',
        key='start_minute_band',
        group=('band', 'start_minute',
               ((360, 'before_0600'), (1080, '0600_to_1759')), '1800_plus'),
        measures=(('sum', 'rate_cents_per_kwh', 'total_rate_cents_per_kwh'),
            ('distinct', 'tariff_id', 'distinct_tariffs'),),
        totals=('records', 'total_rate_cents_per_kwh'))

"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def tariff_band_tariff_status_split(conn: sqlite3.Connection) -> Record:
    """Tariff Band records by tariff status across the estate."""
    return split_report(conn, 'tariff_band', rows_key='tariff_band_tariff_status_rows',
        key='tariff_status', group=('joined', 'tariff', 'status'),
        labels=('draft', 'active', 'retired'),
        measures=(('sum', 'rate_cents_per_kwh', 'total_rate_cents_per_kwh'),
            ('distinct', 'tariff_id', 'distinct_tariffs'),),
        totals=('records', 'total_rate_cents_per_kwh'))


def roaming_partner_status_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by status across the estate."""
    return split_report(conn, 'roaming_partner', rows_key='roaming_partner_status_rows',
        key='status', group=('column', 'status'),
        labels=('active', 'suspended', 'terminated'),
        measures=(('sum', 'commission_bps', 'total_commission_bps'),),
        totals=('records', 'total_commission_bps'))


def roaming_partner_settlement_currency_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by settlement currency across the estate."""
    return split_report(conn, 'roaming_partner',
        rows_key='roaming_partner_settlement_currency_rows',
        key='settlement_currency', group=('column', 'settlement_currency'),
        measures=(('sum', 'commission_bps', 'total_commission_bps'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'suspended', 'suspended_records'),),
        totals=('records', 'total_commission_bps'))


def roaming_partner_commission_bps_band_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by commission bps band across the estate."""
    return split_report(conn, 'roaming_partner',
        rows_key='roaming_partner_commission_bps_band_rows',
        key='commission_bps_band',
        group=('band', 'commission_bps',
               ((500, 'under_500bps'), (1000, '500_to_999bps')), '1000_plus_bps'),
        measures=(('sum', 'commission_bps', 'total_commission_bps'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'suspended', 'suspended_records'),),
        totals=('records', 'total_commission_bps'))


def settlement_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by status in a period."""
    return split_report(conn, 'settlement', rows_key='settlement_status_rows',
        key='status', group=('column', 'status'),
        labels=('draft', 'issued', 'paid', 'disputed', 'cancelled'),
        measures=(('distinct', 'roaming_partner_id', 'distinct_roaming_partners'),),
        totals=('records',), date_column='period_start', period=(start, end))


def settlement_roaming_partner_status_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by roaming partner status in a period."""
    return split_report(conn, 'settlement', rows_key='settlement_roaming_partner_status_rows',
        key='roaming_partner_status', group=('joined', 'roaming_partner', 'status'),
        labels=('active', 'suspended', 'terminated'),
        measures=(('distinct', 'roaming_partner_id', 'distinct_roaming_partners'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records'),),
        totals=('records',), date_column='period_start', period=(start, end))

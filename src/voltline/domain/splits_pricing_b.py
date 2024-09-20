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
        labels=('draft', 'active', 'retired'))


def roaming_partner_status_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by status across the estate."""
    return split_report(conn, 'roaming_partner', rows_key='roaming_partner_status_rows',
        key='status', group=('column', 'status'),
        labels=('active', 'suspended', 'terminated'))


def roaming_partner_settlement_currency_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by settlement currency across the estate."""
    return split_report(conn, 'roaming_partner',
        rows_key='roaming_partner_settlement_currency_rows',
        key='settlement_currency', group=('column', 'settlement_currency'))


def roaming_partner_commission_bps_band_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by commission bps band across the estate."""
    return split_report(conn, 'roaming_partner',
        rows_key='roaming_partner_commission_bps_band_rows',
        key='commission_bps_band',
        group=('band', 'commission_bps',
               ((500, 'under_500bps'), (1000, '500_to_999bps')), '1000_plus_bps'))


def settlement_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by status in a period."""
    return split_report(conn, 'settlement', rows_key='settlement_status_rows',
        key='status', group=('column', 'status'),
        labels=('draft', 'issued', 'paid', 'disputed', 'cancelled'), period=(start, end))


def settlement_roaming_partner_status_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by roaming partner status in a period."""
    return split_report(conn, 'settlement', rows_key='settlement_roaming_partner_status_rows',
        key='roaming_partner_status', group=('joined', 'roaming_partner', 'status'),
        labels=('active', 'suspended', 'terminated'), period=(start, end))

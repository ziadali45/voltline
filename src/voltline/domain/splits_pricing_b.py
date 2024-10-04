"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def tariff_band_tariff_status_split(conn: sqlite3.Connection) -> Record:
    """Tariff Band records by tariff status across the estate."""
    return split_report(conn, 'tariff_band', 'tariff_status', ('joined', 'tariff', 'status'))


def roaming_partner_status_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by status across the estate."""
    return split_report(conn, 'roaming_partner', 'status', ('column', 'status'))


def roaming_partner_settlement_currency_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by settlement currency across the estate."""
    return split_report(conn, 'roaming_partner', 'settlement_currency',
                        ('column', 'settlement_currency'))


def roaming_partner_commission_bps_band_split(conn: sqlite3.Connection) -> Record:
    """Roaming Partner records by commission bps band across the estate."""
    return split_report(conn, 'roaming_partner', 'commission_bps_band',
                        ('band', 'commission_bps',
                        ((500, 'under_500bps'), (1000, '500_to_999bps')), '1000_plus_bps'))


def settlement_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by status in a period."""
    return split_report(conn, 'settlement', 'status', ('column', 'status'), period=(start, end))


def settlement_roaming_partner_status_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by roaming partner status in a period."""
    return split_report(conn, 'settlement', 'roaming_partner_status',
                        ('joined', 'roaming_partner', 'status'), period=(start, end))

"""Split reports: estate records by status, band and label."""

from __future__ import annotations

import sqlite3

from voltline.domain.split import split_report
from voltline.store import Record


def connector_max_power_kw_band_split(conn: sqlite3.Connection) -> Record:
    """Connector records by max power kw band across the estate."""
    return split_report(conn, 'connector', rows_key='connector_max_power_kw_band_rows',
        key='max_power_kw_band',
        group=('band', 'max_power_kw',
               ((50, 'under_50kw'), (150, '50_to_149kw')), '150_plus_kw'))


def connector_cable_length_m_band_split(conn: sqlite3.Connection) -> Record:
    """Connector records by cable length m band across the estate."""
    return split_report(conn, 'connector', rows_key='connector_cable_length_m_band_rows',
        key='cable_length_m_band',
        group=('band', 'cable_length_m',
               ((5, 'under_5m'), (10, '5_to_9m')), '10_plus_m'))


def connector_charge_point_status_split(conn: sqlite3.Connection) -> Record:
    """Connector records by charge point status across the estate."""
    return split_report(conn, 'connector', rows_key='connector_charge_point_status_rows',
        key='charge_point_status', group=('joined', 'charge_point', 'status'),
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'))

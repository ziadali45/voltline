"""Split reports: booking records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def meter_reading_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Meter Reading records by age band as of a date."""
    return split_report(conn, 'meter_reading', 'age_band', ('age', 'recorded_at'), today=today)

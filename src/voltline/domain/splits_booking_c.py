"""Split reports: booking records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report
from voltline.store import Record


def meter_reading_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Meter Reading records by age band as of a date.

    meter mwh totals grouped by age band;
    Empty age band slices stay at zero in this split
    for meter reading records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zmrab21.recorded_at) < "
        "7 THEN 'under_7d' WHEN julianday(?) - julianday(zmrab21.recorded_at) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zmrab21.recorded_at) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zmrab21.meter_mwh), 0) AS total_meter_mwh, COUNT(DISTINCT "
        "zmrab21.session_id) AS distinct_sessions FROM meter_readings zmrab21 WHERE "
        "zmrab21.recorded_at <= ? GROUP BY age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='meter_reading_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_meter_mwh', 'distinct_sessions'),
        key="age_band", totals=('records', 'total_meter_mwh'))


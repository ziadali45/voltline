"""Split reports: booking records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import today_split

meter_reading_age_band_split = today_split(
    "meter_reading",
    "age_band",
    ("age", "recorded_at"),
    "Meter Reading records by age band as of a date.",
)

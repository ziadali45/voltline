"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

renewable_certificate_weekday_split = period_split(
    "renewable_certificate",
    "weekday",
    ("weekday", "period_start"),
    "Renewable Certificate records by weekday in a period.",
)

renewable_certificate_age_band_split = today_split(
    "renewable_certificate",
    "age_band",
    ("age", "period_start"),
    "Renewable Certificate records by age band as of a date.",
)

"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

settlement_month_split = period_split(
    "settlement", "month", ("month", "period_start"), "Settlement records by month in a period."
)

settlement_weekday_split = period_split(
    "settlement",
    "weekday",
    ("weekday", "period_start"),
    "Settlement records by weekday in a period.",
)

settlement_age_band_split = today_split(
    "settlement",
    "age_band",
    ("age", "period_start"),
    "Settlement records by age band as of a date.",
)

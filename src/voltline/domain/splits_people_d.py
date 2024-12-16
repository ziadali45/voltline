"""Split reports: people records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

api_key_month_split = period_split(
    "api_key", "month", ("month", "expires_at"), "Api Key records by month in a period."
)

api_key_weekday_split = period_split(
    "api_key", "weekday", ("weekday", "expires_at"), "Api Key records by weekday in a period."
)

api_key_day_part_split = period_split(
    "api_key", "day_part", ("day_part", "expires_at"), "Api Key records by day part in a period."
)

api_key_age_band_split = today_split(
    "api_key", "age_band", ("age", "expires_at"), "Api Key records by age band as of a date."
)

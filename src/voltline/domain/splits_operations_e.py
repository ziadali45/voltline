"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

firmware_campaign_target_version_split = period_split(
    "firmware_campaign",
    "target_version",
    ("column", "target_version"),
    "Firmware Campaign records by target version in a period.",
)

firmware_campaign_month_split = period_split(
    "firmware_campaign",
    "month",
    ("month", "scheduled_for"),
    "Firmware Campaign records by month in a period.",
)

firmware_campaign_weekday_split = period_split(
    "firmware_campaign",
    "weekday",
    ("weekday", "scheduled_for"),
    "Firmware Campaign records by weekday in a period.",
)

firmware_campaign_age_band_split = today_split(
    "firmware_campaign",
    "age_band",
    ("age", "scheduled_for"),
    "Firmware Campaign records by age band as of a date.",
)

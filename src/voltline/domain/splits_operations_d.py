"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

load_event_site_status_split = period_split(
    "load_event",
    "site_status",
    ("joined", "site", "status"),
    "Load Event records by site status in a period.",
)

load_event_month_split = period_split(
    "load_event", "month", ("month", "starts_at"), "Load Event records by month in a period."
)

load_event_weekday_split = period_split(
    "load_event", "weekday", ("weekday", "starts_at"), "Load Event records by weekday in a period."
)

load_event_day_part_split = period_split(
    "load_event",
    "day_part",
    ("day_part", "starts_at"),
    "Load Event records by day part in a period.",
)

load_event_age_band_split = today_split(
    "load_event", "age_band", ("age", "starts_at"), "Load Event records by age band as of a date."
)

firmware_campaign_status_split = period_split(
    "firmware_campaign",
    "status",
    ("column", "status"),
    "Firmware Campaign records by status in a period.",
)

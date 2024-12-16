"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

maintenance_job_month_split = period_split(
    "maintenance_job",
    "month",
    ("month", "scheduled_for"),
    "Maintenance Job records by month in a period.",
)

maintenance_job_weekday_split = period_split(
    "maintenance_job",
    "weekday",
    ("weekday", "scheduled_for"),
    "Maintenance Job records by weekday in a period.",
)

maintenance_job_age_band_split = today_split(
    "maintenance_job",
    "age_band",
    ("age", "scheduled_for"),
    "Maintenance Job records by age band as of a date.",
)

load_event_status_split = period_split(
    "load_event", "status", ("column", "status"), "Load Event records by status in a period."
)

load_event_reason_split = period_split(
    "load_event", "reason", ("column", "reason"), "Load Event records by reason in a period."
)

load_event_cap_kw_band_split = period_split(
    "load_event",
    "cap_kw_band",
    ("band", "cap_kw", ((100, "under_100kw"), (400, "100_to_399kw")), "400_plus_kw"),
    "Load Event records by cap kw band in a period.",
)

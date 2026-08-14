"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

load_event_site_status_split = declare_report("load_event", ("joined", "site", "status"))

load_event_month_split = declare_report("load_event", ("month", "starts_at"))

load_event_weekday_split = declare_report("load_event", ("weekday", "starts_at"))

load_event_day_part_split = declare_report("load_event", ("day_part", "starts_at"))

load_event_age_band_split = declare_report("load_event", ("age", "starts_at"))

firmware_campaign_status_split = declare_report("firmware_campaign", ("column", "status"))

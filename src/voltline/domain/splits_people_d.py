"""Split reports: people records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

api_key_month_split = declare_report("api_key", ("month", "expires_at"))

api_key_weekday_split = declare_report("api_key", ("weekday", "expires_at"))

api_key_day_part_split = declare_report("api_key", ("day_part", "expires_at"))

api_key_age_band_split = declare_report("api_key", ("age", "expires_at"))

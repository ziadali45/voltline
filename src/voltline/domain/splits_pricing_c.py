"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

settlement_month_split = declare_report("settlement", ("month", "period_start"))

settlement_weekday_split = declare_report("settlement", ("weekday", "period_start"))

settlement_age_band_split = declare_report("settlement", ("age", "period_start"))

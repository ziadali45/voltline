"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

renewable_certificate_weekday_split = declare_report(
    "renewable_certificate", ("weekday", "period_start")
)

renewable_certificate_age_band_split = declare_report(
    "renewable_certificate", ("age", "period_start")
)

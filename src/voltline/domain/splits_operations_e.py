"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

firmware_campaign_target_version_split = declare_report(
    "firmware_campaign", ("column", "target_version")
)

firmware_campaign_month_split = declare_report("firmware_campaign", ("month", "scheduled_for"))

firmware_campaign_weekday_split = declare_report("firmware_campaign", ("weekday", "scheduled_for"))

firmware_campaign_age_band_split = declare_report("firmware_campaign", ("age", "scheduled_for"))

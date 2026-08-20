"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

maintenance_job_month_split = declare_report("maintenance_job", ("month", "scheduled_for"))

maintenance_job_weekday_split = declare_report("maintenance_job", ("weekday", "scheduled_for"))

maintenance_job_age_band_split = declare_report("maintenance_job", ("age", "scheduled_for"))

load_event_status_split = declare_report("load_event", ("column", "status"))

load_event_reason_split = declare_report("load_event", ("column", "reason"))

load_event_cap_kw_band_split = declare_report(
    "load_event", ("band", "cap_kw", ((100, "under_100kw"), (400, "100_to_399kw")), "400_plus_kw")
)

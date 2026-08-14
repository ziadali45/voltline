"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

fault_status_split = declare_report("fault", ("column", "status"))

fault_severity_split = declare_report("fault", ("column", "severity"))

fault_source_split = declare_report("fault", ("column", "source"))

fault_charge_point_status_split = declare_report("fault", ("joined", "charge_point", "status"))

fault_month_split = declare_report("fault", ("month", "reported_at"))

fault_weekday_split = declare_report("fault", ("weekday", "reported_at"))

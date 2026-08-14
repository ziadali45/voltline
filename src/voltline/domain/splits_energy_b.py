"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

storage_unit_month_split = declare_report("storage_unit", ("month", "installed_on"))

storage_unit_weekday_split = declare_report("storage_unit", ("weekday", "installed_on"))

storage_unit_age_band_split = declare_report("storage_unit", ("age", "installed_on"))

storage_dispatch_status_split = declare_report("storage_dispatch", ("column", "status"))

storage_dispatch_direction_split = declare_report("storage_dispatch", ("column", "direction"))

storage_dispatch_reason_split = declare_report("storage_dispatch", ("column", "reason"))

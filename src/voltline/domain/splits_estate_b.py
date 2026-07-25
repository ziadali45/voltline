"""Split reports: estate records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

charge_point_site_status_split = declare_report("charge_point", ("joined", "site", "status"))

charge_point_month_split = declare_report("charge_point", ("month", "installed_on"))

charge_point_weekday_split = declare_report("charge_point", ("weekday", "installed_on"))

charge_point_age_band_split = declare_report("charge_point", ("age", "installed_on"))

connector_status_split = declare_report("connector", ("column", "status"))

connector_standard_split = declare_report("connector", ("column", "standard"))

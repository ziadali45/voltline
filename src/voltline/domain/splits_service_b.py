"""Split reports: service records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

service_contract_month_split = declare_report("service_contract", ("month", "starts_on"))

service_contract_weekday_split = declare_report("service_contract", ("weekday", "starts_on"))

service_contract_age_band_split = declare_report("service_contract", ("age", "starts_on"))

inspection_status_split = declare_report("inspection", ("column", "status"))

inspection_kind_split = declare_report("inspection", ("column", "kind"))

inspection_inspector_split = declare_report("inspection", ("column", "inspector"))

"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

storage_unit_status_split = declare_report("storage_unit", ("column", "status"))

storage_unit_chemistry_split = declare_report("storage_unit", ("column", "chemistry"))

storage_unit_name_split = declare_report("storage_unit", ("column", "name"))

storage_unit_capacity_kwh_band_split = declare_report(
    "storage_unit",
    ("band", "capacity_kwh", ((500, "under_500kwh"), (1000, "500_to_999kwh")), "1000_plus_kwh"),
)

storage_unit_max_discharge_kw_band_split = declare_report(
    "storage_unit",
    ("band", "max_discharge_kw", ((250, "under_250kw"), (500, "250_to_499kw")), "500_plus_kw"),
)

storage_unit_site_status_split = declare_report("storage_unit", ("joined", "site", "status"))

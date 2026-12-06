from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from zen_creator import Attribute, DatasetCollection, SourceInformation

from zen_europe.datasets.datasets.financial.dea import DEA
from zen_europe.datasets.datasets.technology.biochar_market_report import (
    BiocharMarketReport,
)
from zen_europe.utils.utils import format_capacity_existing

if TYPE_CHECKING:
    from pathlib import Path

    from zen_creator import ConversionTechnology, Dataset


class ExistingCapacityPyrolysis(DatasetCollection):
    """Market report additions in GW of the pyrolysis reference output."""

    name = "existing_capacity_pyrolysis"

    def __init__(self, source_path: Path | str):
        super().__init__(source_path=source_path)

    def _get_data(self) -> dict[str, Dataset[Any]]:
        """Load all available data sources."""
        if self.source_path is None:
            raise ValueError("source_path must be set to load the dataset collection.")
        return {
            "biochar_market_report": BiocharMarketReport(self.source_path),
            "dea": DEA(source_path=self.source_path),
        }

    def get_capacity_existing(self, element: ConversionTechnology) -> Attribute:
        """Use the reported biochar basis, converting only for oil-reference plants."""
        reference = element.reference_carrier.default_value
        biochar = cast(BiocharMarketReport, self.data["biochar_market_report"])
        capacity = biochar.calculate_capacity_addition(element)
        if reference == ["biochar"]:
            basis = "reported on the biochar output basis."
        elif reference == ["oil"]:
            dea = cast(DEA, self.data["dea"])
            capacity = capacity / dea.get_pyrolysis_biochar_per_oil()
            basis = "converted to oil output using the DEA biochar-to-oil ratio."
        else:
            raise ValueError(f"Unsupported pyrolysis reference carrier: {reference}")
        return element.capacity_existing.set_data(
            default_value=0,
            df=format_capacity_existing(capacity.stack()),
            unit="GW",
            source=SourceInformation(
                description=(
                    "Regional biochar production capacity (not actual production) "
                    "is split equally among the selected countries. The 2019–2020 "
                    "estimates are attributed to the 2023/2024 market report and "
                    "have not been independently verified; the 2021–2026 estimates "
                    "are read from the 2025/2026 chart. Additions are converted at "
                    f"25 GJ/t and 8760 h/year and {basis}"
                ),
                metadata=self.metadata,
            ),
        )

"""Historical worldwide production of commercial olivine."""

from pathlib import Path

import pandas as pd
from zen_creator import Dataset, MetaData


class CommercialOlivineProduction(Dataset[pd.Series]):
    """Production benchmark covering olivine and olivine-bearing rock."""

    name = "commercial_olivine_production"

    def _set_metadata(self) -> MetaData:
        return MetaData(
            name=self.name,
            title=(
                "Energy demand and savings opportunities in the supply of limestone "
                "and olivine-rich rocks for geochemical carbon dioxide removal"
            ),
            author=["De Marco et al."],
            publication="Environmental Research Letters",
            publication_year=2024,
            doi="10.1088/1748-9326/ad4efb",
            note=(
                "Worldwide commercial production in 2017, including olivine-bearing "
                "rock. Historical scale benchmark for the optional shared olivine-cap "
                "sensitivity."
            ),
        )

    def _set_path(self) -> Path:
        if self.source_path is None:
            raise ValueError("source_path is required for olivine production data.")
        return (
            Path(self.source_path)
            / "03-technology/electrochemical_oae"
            / "commercial_olivine_production.csv"
        )

    def _set_data(self) -> pd.Series:
        return pd.read_csv(self.path)["commercial_olivine_mt_per_year"]

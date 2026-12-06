"""Source data for the liming OAE pathway."""

from pathlib import Path

import pandas as pd
from zen_creator import Dataset, MetaData


class KowalczykOceanLiming(Dataset[pd.Series]):
    """Ocean liming calculations."""

    name = "kowalczyk_ocean_liming"

    def _set_metadata(self) -> MetaData:
        return MetaData(
            name=self.name,
            title="Ocean liming calculations",
            author=["Kowalczyk et al."],
            publication="Environmental Research Letters",
            publication_year=2024,
            url="https://oceanrep.geomar.de/60524/3/erlad5192supp1.xlsx",
            note=(
                "In the workbook, the Distribution sheet gives discharge (D25, "
                "rounded to 30 t/h) and ship fuel (D35-D36). Cost and energy "
                "estimate, D4, gives the central gross uptake of "
                "1.5 mol CO2/mol Ca(OH)2. ZEN-Europe sets the uptake timing."
            ),
        )

    def _set_path(self) -> Path:
        if self.source_path is None:
            raise ValueError("source_path is required for liming source data.")
        return (
            Path(self.source_path)
            / "03-technology/oae_liming"
            / "kowalczyk_ocean_liming.csv"
        )

    def _set_data(self) -> pd.Series:
        data = pd.read_csv(self.path, index_col="parameter")["value"]
        return pd.to_numeric(data, errors="raise")

    def get_value(self, parameter: str) -> float:
        """Return a source coefficient in the units recorded in the CSV."""
        return float(self.data.loc[parameter])

    def get_gross_uptake_tco2_per_t(self) -> float:
        """Convert the source molar ratio to tonnes CO₂ per tonne of dry hydrate."""
        return self.get_value("uptake_mol_per_mol") * 44.01 / 74.1

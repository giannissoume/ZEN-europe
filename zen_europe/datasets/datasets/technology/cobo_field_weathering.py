"""Cobo and Guillén-Gosálbez's temperature-normalized field Base case."""

import pandas as pd
from zen_creator import Dataset, MetaData


class CoboFieldWeathering(Dataset[pd.Series]):
    """Workbook field Base case at 15°C and 267 µm p80."""

    name = "cobo_field_weathering"
    # H14 of "2. LCIs year 0" and "3. LCIs subsequent years", respectively.
    INITIAL_BASALT_T_PER_TCO2 = 69.9062230049315
    SUBSEQUENT_BASALT_T_PER_TCO2 = 3.9779204604771325
    REMOVAL_POTENTIAL = 1 / SUBSEQUENT_BASALT_T_PER_TCO2
    ANNUAL_FRACTION = SUBSEQUENT_BASALT_T_PER_TCO2 / INITIAL_BASALT_T_PER_TCO2

    def _set_metadata(self) -> MetaData:
        return MetaData(
            name=self.name,
            title="Enhanced weathering datasets, 15°C-normalized field Base case",
            author=["Selene Cobo", "Gonzalo Guillén-Gosálbez"],
            publication="Zenodo and Environmental Science & Technology",
            publication_year=2026,
            doi="10.5281/zenodo.19073284",
            url="https://zenodo.org/records/19073284",
            note=(
                "Workbook Base case H14 of '2. LCIs year 0' and H14 of "
                "'3. LCIs subsequent years'. Cobo and Guillén-Gosálbez, "
                "doi:10.1021/acs.est.6c08993, Supporting Information SE10–SE12, "
                "SE14 and SE16–SE21. The inferred weathering rate is normalized to "
                "15°C. The eventual potential already includes the 0.775 factor. "
                "The remaining-rock model extrapolates beyond the four annual "
                "50 t/ha applications in Beerling et al. (doi:10.1073/pnas.2319436121)."
            ),
        )

    def _set_path(self) -> None:
        return None

    def _set_data(self) -> pd.Series:
        return pd.Series(
            {
                "removal_potential": self.REMOVAL_POTENTIAL,
                "annual_fraction": self.ANNUAL_FRACTION,
            }
        )

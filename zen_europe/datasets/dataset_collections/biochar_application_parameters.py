"""Biochar application inputs, retained-carbon credit, costs, and land ceiling."""

from __future__ import annotations

from typing import Any, cast

import numpy as np
from zen_creator import Attribute, ConversionTechnology, DatasetCollection
from zen_creator.datasets.datasets.metadata import SourceInformation

from zen_europe.datasets.datasets.energy_system.worldbank_arable_land import (
    WorldBankArableLand,
)
from zen_europe.datasets.datasets.financial.ECB import ECBInflation
from zen_europe.datasets.datasets.technology.dalgaard_application_diesel import (
    DalgaardApplicationDiesel,
)
from zen_europe.datasets.datasets.technology.eu_biochar_application_limit import (
    EuBiocharApplicationLimit,
)
from zen_europe.datasets.datasets.technology.eurofins_straw_biochar import (
    EurofinsStrawBiochar,
)
from zen_europe.datasets.datasets.technology.ipcc_biochar_permanence import (
    IpccBiocharPermanence,
)
from zen_europe.datasets.datasets.technology.teichmann_biochar_application_cost import (
    TeichmannBiocharApplicationCost,
)
from zen_europe.utils.constants import Constants


class BiocharApplicationParameters(DatasetCollection):
    """Convert the biochar-application literature values to model units."""

    name = "biochar_application_parameters"
    CO2_PER_CARBON = 44 / 12

    def _get_data(self) -> dict[str, Any]:
        if self.source_path is None:
            raise ValueError("source_path must be set to load the dataset collection.")
        return {
            "eurofins_straw_biochar": EurofinsStrawBiochar(self.source_path),
            "ipcc_biochar_permanence": IpccBiocharPermanence(self.source_path),
            "dalgaard_application_diesel": DalgaardApplicationDiesel(self.source_path),
            "teichmann_biochar_application_cost": TeichmannBiocharApplicationCost(
                self.source_path
            ),
            "ecb_inflation": ECBInflation(self.source_path),
            "worldbank_arable_land": WorldBankArableLand(self.source_path),
            "eu_biochar_application_limit": EuBiocharApplicationLimit(self.source_path),
        }

    @property
    def _biochar_mwh_per_ton(self) -> float:
        return Constants.BIOCHAR_GWH_PER_TON * 1000

    @property
    def _eurofins(self) -> EurofinsStrawBiochar:
        return cast(EurofinsStrawBiochar, self.data["eurofins_straw_biochar"])

    @property
    def _ipcc(self) -> IpccBiocharPermanence:
        return cast(IpccBiocharPermanence, self.data["ipcc_biochar_permanence"])

    @property
    def _dalgaard(self) -> DalgaardApplicationDiesel:
        return cast(DalgaardApplicationDiesel, self.data["dalgaard_application_diesel"])

    @property
    def _teichmann(self) -> TeichmannBiocharApplicationCost:
        return cast(
            TeichmannBiocharApplicationCost,
            self.data["teichmann_biochar_application_cost"],
        )

    @property
    def _ecb(self) -> ECBInflation:
        return cast(ECBInflation, self.data["ecb_inflation"])

    def diesel_mwh_per_mwh_biochar(self) -> float:
        """Diesel energy per MWh of dry biochar applied."""
        diesel_mwh_per_ton = (
            self._dalgaard.get_diesel_liter_per_ton()
            * Constants.DIESEL_KWH_PER_LITER
            / 1000
        )
        return diesel_mwh_per_ton / self._biochar_mwh_per_ton

    def stored_co2_ton_per_mwh_biochar(self) -> float:
        """Retained CO2, tonnes per MWh of dry biochar applied."""
        stored_co2_per_ton = (
            self._eurofins.get_organic_carbon_fraction()
            * self._ipcc.get_retained_fraction()
            * self.CO2_PER_CARBON
        )
        return stored_co2_per_ton / self._biochar_mwh_per_ton

    def cost_eur_per_mwh_biochar(self, price_year: int) -> float:
        """Inflated non-fuel service cost, Euro per MWh of dry biochar."""
        inflation = self._ecb.get_inflation_rate(
            base_year=self._teichmann.get_cost_year(),
            target_year=price_year,
        )
        return (
            self._teichmann.get_cost_eur_per_ton()
            * inflation
            / self._biochar_mwh_per_ton
        )

    def get_conversion_factor(self, element: ConversionTechnology) -> Attribute:
        """Field diesel and regional freight per unit of applied dry biochar."""
        delivery_km = element.settings.biochar_cdr.delivery_km
        return element.conversion_factor.set_data(
            default_value=[
                {
                    "diesel": {
                        "default_value": self.diesel_mwh_per_mwh_biochar(),
                        "unit": "GWh/GWh",
                    }
                },
                {
                    "truck_mileage": {
                        "default_value": delivery_km / self._biochar_mwh_per_ton,
                        "unit": "tkm/MWh",
                    }
                },
            ],
            source=SourceInformation(
                description=(
                    "Use manure loading and spreading from Dalgaard et al. (2001), "
                    "Table 2, as a proxy of 0.6 L diesel per tonne of dry biochar. "
                    "Use the existing freight sector and assume a delivery "
                    f"distance of {delivery_km:g} km. "
                    "Inputs are converted to the biochar reference using 10 kWh/L "
                    "diesel and 25 GJ/t biochar."
                ),
                metadata=self.metadata,
            ),
        )

    def get_carbon_intensity_technology(
        self, element: ConversionTechnology
    ) -> Attribute:
        """Negative emission credit of soil-applied biochar."""
        return element.carbon_intensity_technology.set_data(
            default_value=-self.stored_co2_ton_per_mwh_biochar(),
            unit="ton/MWh",
            source=SourceInformation(
                description=(
                    "Multiply the Eurofins organic carbon fraction (0.75) by IPCC "
                    "100-year retention (0.80 for medium-temperature pyrolysis) "
                    "and 44/12 to obtain 2.2 tCO2/t dry biochar. Convert at 25 GJ/t. "
                    "Credit only soil application."
                ),
                metadata=self.metadata,
            ),
        )

    def get_opex_specific_variable(self, element: ConversionTechnology) -> Attribute:
        """Non-fuel application-service cost."""
        return element.opex_specific_variable.set_data(
            default_value=self.cost_eur_per_mwh_biochar(element.settings.time.price_year),
            unit="Euro/MWh",
            source=SourceInformation(
                description=(
                    "Use 6.23 EUR2012/t dry biochar from Teichmann (2015), Table 34, "
                    "as a non-fuel spreading cost proxy. Adjust with ECB inflation "
                    "and convert at 25 GJ/t. Account for diesel and delivery "
                    "separately. Assume routine tillage incorporates the biochar."
                ),
                metadata=self.metadata,
            ),
        )

    def get_capacity_limit(self, element: ConversionTechnology) -> Attribute:
        """Annualized land ceiling expressed in biochar-reference MW."""
        cfg = element.settings.biochar_cdr
        land = cast(WorldBankArableLand, self.data["worldbank_arable_land"])
        allowance = cast(
            EuBiocharApplicationLimit, self.data["eu_biochar_application_limit"]
        )
        annual_t_per_ha = (
            allowance.get_cumulative_limit_t_per_ha()
            / cfg.deployment_period_years
        )
        nodes = list(element.model.config.system.set_nodes)
        arable_ha = land.get_arable_land_ha(nodes)
        invalid = ~np.isfinite(arable_ha) | (arable_ha < 0)
        if invalid.any():
            raise ValueError(
                "BCR requires finite nonnegative arable areas; invalid nodes: "
                f"{arable_ha.index[invalid].tolist()}"
            )
        limit = (
            arable_ha
            * cfg.eligible_arable_fraction
            * annual_t_per_ha
            * self._biochar_mwh_per_ton
            / Constants.HOURS_PER_YEAR
        )
        limit.name = "capacity_limit"
        limit.index.name = "node"
        return element.capacity_limit.set_data(
            df=limit,
            unit="MW",
            source=SourceInformation(
                description=(
                    "Divide the EU cumulative certification benchmark of 50 t/ha "
                    "by the assumed fixed "
                    f"{cfg.deployment_period_years:g}-year "
                    "spreading period. Apply the annual rate to World Bank arable "
                    f"land ({land.YEAR}), with an eligible fraction of "
                    f"{cfg.eligible_arable_fraction:g} at "
                    "all nodes. Convert at 25 GJ/t and 8760 h/year. Apply the "
                    "limit independently each year. Assume zero previous "
                    "spreading and a separate land allowance for ERW."
                ),
                metadata=self.metadata,
            ),
        )

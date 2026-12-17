"""Prepare attributes for the bundled in-plant seawater mineralization pathway."""

import pandas as pd
from zen_creator import (
    AssumptionInformation,
    Attribute,
    Dataset,
    DatasetCollection,
    SourceInformation,
)
from zen_creator.datasets.datasets.metadata import MetaData
from zen_creator.utils.settings import Settings

from zen_europe.datasets.datasets.energy_system.marine_regions_eez import (
    MarineRegionsEez,
)
from zen_europe.datasets.datasets.financial.ECB import ECBDollar2Euro, ECBInflation
from zen_europe.datasets.datasets.technology.chen_seawater_mineralization import (
    ChenSeawaterMineralization,
)
from zen_europe.datasets.datasets.technology.commercial_olivine_production import (
    CommercialOlivineProduction,
)
from zen_europe.utils.constants import Constants


class ElectrochemicalOaeParameters(DatasetCollection):
    """Normalize Chen's first-of-a-kind package on olivine input or hydrogen output."""

    name = "electrochemical_oae_parameters"

    def _get_data(self) -> dict[str, Dataset]:
        return {
            "plant": ChenSeawaterMineralization(self.source_path),
            "exchange": ECBDollar2Euro(self.source_path),
            "inflation": ECBInflation(self.source_path),
        }

    def _value(self, parameter: str) -> float:
        return self.data["plant"].get_value(parameter)

    def get_olivine_cap_config(self, override_mt_per_year: float | None) -> dict:
        """Resolve the optional shared annual cap and preserve its provenance."""
        if override_mt_per_year is not None:
            return {
                "cap_t_per_year": override_mt_per_year * 1e6,
                "basis": "scenario_override",
            }
        source = CommercialOlivineProduction(self.source_path)
        return {
            "cap_t_per_year": float(source.data.item()) * 1e6,
            "basis": "global_commercial_olivine_2017",
            "source_doi": source.metadata.doi,
        }

    def _dollar_factor(self, settings: Settings) -> float:
        year = settings.electrochemical_oae.assumed_cost_year
        return self.data["exchange"].get_dollar2euro(year) * self.data[
            "inflation"
        ].get_inflation_rate(year, settings.time.price_year)

    def get_nameplate_tph(self) -> float:
        """Return rated throughput before the annual uptime derating."""
        return self._removal_to_nameplate_tph(self._value("annual_removal"))

    def _removal_to_nameplate_tph(self, annual_removal: float) -> float:
        return (
            annual_removal
            * self._value("rock_requirement")
            / (Constants.HOURS_PER_YEAR * self._value("uptime"))
        )

    def _hydrogen_gwh_per_t_olivine(self) -> float:
        hydrogen_kg_per_t = (
            self._value("annual_hydrogen")
            * 1000
            / self._value("annual_removal")
            / self._value("rock_requirement")
        )
        return hydrogen_kg_per_t * Constants.HYDROGEN_KWH_PER_KG / 1e6

    def _reference_per_t_olivine(self, settings: Settings) -> float:
        if settings.electrochemical_oae.reference_carrier == "hydrogen":
            return 1000 * self._hydrogen_gwh_per_t_olivine()
        return 1.0

    def _nameplate_capacity(self, settings: Settings) -> float:
        return self.get_nameplate_tph() * self._reference_per_t_olivine(settings)

    def get_capacity_addition_unbounded(
        self, element, annual_removal: float
    ) -> Attribute:
        """Set the per-node input for the native regional rollout allowance."""
        # ZEN-garden broadcasts this scalar over all country nodes, including
        # countries with a zero capacity limit, and excludes transport edges.
        node_count = len(element.model.config.system.set_nodes)
        if annual_removal == 0:
            source = AssumptionInformation(
                description=(
                    "Set capacity_addition_unbounded to zero. ZEN-garden uses "
                    "earlier builds and qualifying prior capacity with the same "
                    "reference carrier to determine the build allowance."
                ),
            )
        else:
            source = SourceInformation(
                description=(
                    f"Assume Europe can add {annual_removal:g} tCO2/year of rated "
                    "removal capacity per investment period, plus growth from "
                    "earlier builds. Use Chen et al. to convert the assumed amount "
                    "to nameplate capacity and divide by all model nodes."
                ),
                metadata=self.data["plant"].metadata,
            )
        return element.capacity_addition_unbounded.set_data(
            default_value=(
                self._removal_to_nameplate_tph(annual_removal)
                * self._reference_per_t_olivine(element.settings)
                / node_count
            ),
            unit=element.power_unit,
            source=source,
        )

    def get_conversion_factor(self, element) -> Attribute:
        rock = self._value("rock_requirement")
        hydrogen_gwh_per_t = self._hydrogen_gwh_per_t_olivine()
        factors = {
            "electricity": (
                self._value("electricity_requirement") / rock / 1000,
                "GWh/tproduct",
            ),
            "truck_mileage": (
                element.settings.electrochemical_oae.delivery_km,
                "tkm/tproduct",
            ),
            "hydrogen": (hydrogen_gwh_per_t, "GWh/tproduct"),
        }
        if element.settings.electrochemical_oae.reference_carrier == "hydrogen":
            mwh_per_t = 1000 * hydrogen_gwh_per_t
            factors = {
                "olivine": (1 / mwh_per_t, "tproduct/MWh"),
                "electricity": (
                    factors["electricity"][0] / hydrogen_gwh_per_t,
                    "MWh/MWh",
                ),
                "truck_mileage": (factors["truck_mileage"][0] / mwh_per_t, "tkm/MWh"),
            }
        return element.conversion_factor.set_data(
            default_value=[
                {carrier: {"default_value": value, "unit": unit}}
                for carrier, (value, unit) in factors.items()
            ],
            source=SourceInformation(
                description=(
                    "Use Chen et al.'s first-of-a-kind plant to set electricity use "
                    "and hydrogen output per tonne of rock. Represent the alkaline "
                    "rock as olivine and charge freight for the assumed distance."
                ),
                metadata=self.data["plant"].metadata,
            ),
        )

    def get_carbon_intensity(self, element) -> Attribute:
        loss = element.settings.electrochemical_oae.discharge_loss_fraction
        return element.carbon_intensity_technology.set_data(
            default_value=(
                -(1 - loss)
                / self._value("rock_requirement")
                / self._reference_per_t_olivine(element.settings)
            ),
            unit=f"ton/{element.energy_unit}",
            source=SourceInformation(
                description=(
                    "Credit in-plant atmospheric uptake, following La Plante et al., "
                    "Case 2a. Divide by Chen et al.'s 1.5 t rock/tCO2 to express "
                    "removal per tonne of olivine. Convert to the reference carrier "
                    "basis and apply the assumed post-discharge loss "
                    f"fraction of {loss:g}. The default zero is a ZEN-Europe "
                    "assumption, not a measured value or a default from Isometric. "
                    "[Isometric v1.1 §8.3.3]"
                    "(https://registry.isometric.com/protocol/"
                    "electrolytic-seawater-mineralization/1.1) requires quantifying "
                    "relevant losses or justifying why they are negligible."
                ),
                metadata={
                    "plant_design": self.data["plant"].metadata,
                    "uptake_boundary": MetaData(
                        name="la_plante_seawater_mineralization",
                        title=(
                            "Electrolytic Seawater Mineralization and the Mass "
                            "Balances That Demonstrate Carbon Dioxide Removal"
                        ),
                        author=["Erika Callagon La Plante et al."],
                        publication="ACS ES&T Engineering",
                        publication_year=2023,
                        doi="10.1021/acsestengg.3c00004",
                        note="Case 2a: carbonation within the plant.",
                    ),
                },
            ),
        )

    def get_capacity_limit(self, element) -> Attribute:
        nodes = element.model.config.system.set_nodes
        first_year = element.settings.electrochemical_oae.first_available_year
        limits = pd.Series(
            {
                (node, year): (
                    float("inf")
                    if node in MarineRegionsEez.COUNTRIES and year >= first_year
                    else 0.0
                )
                for node in nodes
                for year in element.settings.time.years
            },
            name="capacity_limit",
        ).rename_axis(["node", "year"])
        return element.capacity_limit.set_data(
            df=limits,
            default_value=0,
            unit=element.power_unit,
            source=AssumptionInformation(
                description=(
                    f"Coastal model countries are eligible from {first_year}. "
                    "Deployment assumes suitable sites and treated discharge."
                )
            ),
        )

    def _cost(
        self, attribute: Attribute, value: float, unit: str, settings: Settings
    ) -> Attribute:
        year = settings.electrochemical_oae.assumed_cost_year
        return attribute.set_data(
            default_value=value * self._dollar_factor(settings),
            unit=unit,
            source=SourceInformation(
                description=(
                    f"Treat Chen et al.'s first-of-a-kind estimate as USD{year}. "
                    "Convert to euros and the model price year using ECB data."
                ),
                metadata=self.metadata,
            ),
        )

    def get_price_import(self, element) -> Attribute:
        return self._cost(
            element.price_import,
            self._value("rock_price"),
            "Euro/tproduct",
            element.settings,
        )

    def get_capex(self, element) -> Attribute:
        return self._cost(
            element.capex_specific_conversion,
            self._value("installed_cost") / self._nameplate_capacity(element.settings),
            f"Euro/({element.power_unit})",
            element.settings,
        )

    def get_fixed_opex(self, element) -> Attribute:
        return self._cost(
            element.opex_specific_fixed,
            self._value("fixed_opex_fraction")
            * self._value("installed_cost")
            / self._nameplate_capacity(element.settings),
            f"Euro/({element.power_unit})",
            element.settings,
        )

    def get_max_load(self, element) -> Attribute:
        return element.max_load.set_data(
            default_value=self._value("uptime"),
            source=SourceInformation(
                description="Use Chen et al.'s published plant uptime as maximum load.",
                metadata=self.data["plant"].metadata,
            ),
        )

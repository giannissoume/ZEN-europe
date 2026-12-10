"""Combine production and marine-service inputs for liming OAE."""

from typing import Any

import pandas as pd
from zen_creator import Attribute, DatasetCollection, SourceInformation

from zen_europe.datasets.datasets.carrier.ipcc_emission_factors import (
    IPCCEmissionFactors,
)
from zen_europe.datasets.datasets.energy_system.marine_regions_eez import (
    MarineRegionsEez,
)
from zen_europe.datasets.datasets.financial.ECB import ECBDollar2Euro, ECBInflation
from zen_europe.datasets.datasets.technology.cworthy_liming_timing import (
    CWorthyLimingTiming,
)
from zen_europe.datasets.datasets.technology.desnz_industry_opex import (
    DesnzIndustryOpex,
)
from zen_europe.datasets.datasets.technology.foteinis_hydration import FoteinisHydration
from zen_europe.datasets.datasets.technology.intermodal_charter import IntermodalCharter
from zen_europe.datasets.datasets.technology.jrc_lime_hydration import JrcLimeHydration
from zen_europe.datasets.datasets.technology.kowalczyk_ocean_liming import (
    KowalczykOceanLiming,
)
from zen_europe.datasets.datasets.technology.mitraki_lime_production import (
    MitrakiLimeProduction,
)
from zen_europe.datasets.datasets.technology.pacific_lime_hydrator import (
    PacificLimeHydrator,
)
from zen_europe.datasets.datasets.technology.strefler_marine_allowance import (
    StreflerMarineAllowance,
)
from zen_europe.settings.liming_oae import (
    DELAYED_LIMING_INTENSITY_UNIT,
    LimingOaeSettings,
)
from zen_europe.utils.constants import Constants


class LimingOaeParameters(DatasetCollection):
    """Normalize the integrated plant and chartered application service."""

    name = "liming_oae_parameters"
    HYDRATION_MASS_RATIO = 74.1 / 56.08
    QUICKLIME_T_PER_KILN_DAY = 300

    def _get_data(self) -> dict[str, Any]:
        return {
            "production": MitrakiLimeProduction(self.source_path),
            "gas_carbon": IPCCEmissionFactors(self.source_path),
            "hydration": FoteinisHydration(self.source_path),
            "water": JrcLimeHydration(self.source_path),
            "hydrator": PacificLimeHydrator(self.source_path),
            "fixed_opex": DesnzIndustryOpex(self.source_path),
            "marine": KowalczykOceanLiming(self.source_path),
            "charter": IntermodalCharter(self.source_path),
            "allowance": StreflerMarineAllowance(self.source_path),
            "areas": MarineRegionsEez(self.source_path),
            "exchange": ECBDollar2Euro(self.source_path),
            "inflation": ECBInflation(self.source_path),
        }

    def _value(self, dataset: str, parameter: str) -> float:
        return self.data[dataset].get_value(parameter)

    def _euro_factor(self, year: int, price_year: int) -> float:
        return self.data["inflation"].get_inflation_rate(year, price_year)

    def _dollar_factor(self, year: int, price_year: int) -> float:
        return self.data["exchange"].get_dollar2euro(year) * self._euro_factor(
            year, price_year
        )

    def _attribute(
        self, element, name: str, value: Any, unit: str | None, description: str
    ) -> Attribute:
        return getattr(element, name).set_data(
            default_value=value,
            unit=unit,
            source=SourceInformation(description=description, metadata=self.metadata),
        )

    def get_limestone_t_per_t_hydrate(self) -> float:
        """Limestone throughput for one tonne of dry hydrated lime output."""
        return (
            self._value("production", "limestone_t_per_t_cao")
            / self.HYDRATION_MASS_RATIO
        )

    def get_production_coefficients(self) -> dict[str, float]:
        """Inputs and credited captured output per tonne dry hydrate."""
        r = self.HYDRATION_MASS_RATIO
        power = (
            sum(
                self._value("production", f"{c}_electricity_kwh_per_t_cao")
                for c in ("kiln", "cpu", "asu")
            )
            / r
        )
        process = self._value("production", "process_co2_t_per_t_cao") / r
        gas_mwh = self._value("production", "gas_gj_per_t_cao") / 3.6 / r
        gas_carbon = float(self.data["gas_carbon"].data.loc["natural_gas"])
        return {
            "limestone": self.get_limestone_t_per_t_hydrate(),
            "natural_gas": gas_mwh / 1000,
            "electricity": (
                (power + self._value("hydration", "electricity_kwh_per_t_hydrate"))
                / 1e6
            ),
            "carbon": (
                (process + gas_mwh * gas_carbon)
                * self._value("production", "capture_fraction")
            ),
        }

    def get_water_m3_per_t(self) -> float:
        """Water per tonne of dry hydrate, with density approximated as 1 t/m3."""
        return (
            self._value("water", "water_multiplier")
            * self._value("water", "stoichiometric_water_t_per_t_cao")
            / self.HYDRATION_MASS_RATIO
        )

    def get_capex_euro_per_tph(self, price_year: int) -> float:
        """Installed CAPEX per t dry hydrate/h nameplate, excluding financing."""
        plant = 0.0
        for component in ("kiln", "cpu", "asu"):
            rate = self._value("production", f"{component}_interest")
            life = self._value("production", f"{component}_lifetime")
            crf = rate * (1 + rate) ** life / ((1 + rate) ** life - 1)
            plant += self._value("production", f"{component}_annual_charge") / crf
        plant *= (
            Constants.HOURS_PER_YEAR
            / self.HYDRATION_MASS_RATIO
            * self._euro_factor(2025, price_year)
        )
        hydrator = (
            self._value("hydrator", "package_usd")
            / self._value("hydrator", "capacity_t_per_h")
            * self._dollar_factor(2025, price_year)
        )
        return plant + hydrator

    def get_application_diesel_gwh_per_t(self, cfg: LimingOaeSettings) -> float:
        """Energy-equivalent diesel: discharge, access and slurry auxiliaries."""
        hourly = self._value("marine", "fuel_t_per_h") * self._value(
            "marine", "fuel_mwh_per_t"
        )
        discharge = hourly / self._value("marine", "discharge_t_per_h")
        access = hourly * 24 * cfg.access_days / cfg.cargo_t
        slurry = cfg.slurry_kwh_per_t / 1000 / cfg.generator_efficiency
        return (discharge + access + slurry) / 1000

    def get_application_euro_per_t(
        self, cfg: LimingOaeSettings, price_year: int
    ) -> float:
        """Charter charge per tonne, excluding endogenous fuel cost."""
        daily = self._value("charter", "charter_usd_per_day")
        cost = daily / (24 * self._value("marine", "discharge_t_per_h"))
        cost += daily * (cfg.loading_days + cfg.access_days) / cfg.cargo_t
        return cost * self._dollar_factor(2023, price_year)

    def get_removal_tco2_per_t(self) -> float:
        """Gross ocean uptake; no extra downstream multiplier."""
        return self.data["marine"].get_gross_uptake_tco2_per_t()

    def get_production_conversion_factor(self, element) -> Attribute:
        coefficients = self.get_production_coefficients()
        limestone = coefficients.pop("limestone")  # Implicit unit reference flow.
        coefficients["hydrated_lime"] = 1.0
        units = {
            "hydrated_lime": "tproduct/tproduct",
            "natural_gas": "GWh/tproduct",
            "electricity": "GWh/tproduct",
            "carbon": "tCO2/tproduct",
        }
        return self._attribute(
            element,
            "conversion_factor",
            [
                {k: {"default_value": v / limestone, "unit": units[k]}}
                for k, v in coefficients.items()
            ],
            None,
            "Convert Mitraki's natural-gas oxyfuel inputs from quicklime to dry "
            "hydrate using 74.1/56.08. Add Foteinis et al.'s hydration electricity. "
            f"Divide all flows by {limestone:g} t limestone/t dry hydrate to "
            "reference the limestone input. "
            "Capture is 90% of calcination plus fuel CO2, using the baseline IPCC "
            "natural-gas factor. Captured CO2 enters the carbon network and earns "
            "a credit at geological storage.",
        )

    def get_production_carbon_intensity(self, element) -> Attribute:
        return self._attribute(
            element,
            "carbon_intensity_technology",
            self._value("production", "process_co2_t_per_t_cao")
            / self._value("production", "limestone_t_per_t_cao"),
            "ton/tproduct",
            "Charge gross calcination emissions per tonne of limestone feed. Fuel "
            "emissions are accounted by the gas system; captured carbon is credited "
            "only at storage.",
        )

    def _capex_per_limestone_tph(self, price_year: int) -> float:
        return (
            self.get_capex_euro_per_tph(price_year)
            / self.get_limestone_t_per_t_hydrate()
        )

    def get_production_capex(self, element) -> Attribute:
        return self._attribute(
            element,
            "capex_specific_conversion",
            self._capex_per_limestone_tph(element.settings.time.price_year),
            "Euro/(tproduct/h)",
            "Recover installed costs from Mitraki's annualized component costs "
            "using their reported rates and lifetimes. Convert to dry-hydrate "
            "nameplate capacity at 8760 h/year and add Pacific Lime's hydration "
            "package at 15 t/h. Convert to the model price year using ECB data "
            "and express per t limestone/h nameplate.",
        )

    def get_production_fixed_opex(self, element) -> Attribute:
        return self._attribute(
            element,
            "opex_specific_fixed",
            self._capex_per_limestone_tph(element.settings.time.price_year)
            * self._value("fixed_opex", "fixed_opex_fraction"),
            "Euro/(tproduct/h)",
            "Use the 2.5% annual fixed O&M fallback from DESNZ, p. 23. "
            "Apply it to total production CAPEX, including hydration.",
        )

    def get_production_variable_opex(self, element) -> Attribute:
        cfg = element.settings.liming_oae
        inflation = self._euro_factor(
            cfg.utility_price_year, element.settings.time.price_year
        )
        return self._attribute(
            element,
            "opex_specific_variable",
            self.get_water_m3_per_t()
            * cfg.water_euro_per_m3
            * inflation
            / self.get_limestone_t_per_t_hydrate(),
            "Euro/tproduct",
            "Use about twice the stoichiometric water, as described by JRC. "
            "Price it at an assumed "
            f"{cfg.water_euro_per_m3:g} "
            f"EUR{cfg.utility_price_year}/m3 and adjusted to "
            "the model price year, per tonne of limestone feed. Limestone is "
            "purchased through its carrier, not charged in plant OPEX. No water "
            "network, separate ASU/CPU cooling charge or heat revenue.",
        )

    def get_production_lifetime(self, element) -> Attribute:
        return self._attribute(
            element,
            "lifetime",
            self._value("production", "kiln_lifetime"),
            "1",
            "Use the kiln's 20 years for the combined plant; CPU and ASU source lives "
            "are longer. Aggregate replacement follows the existing model convention.",
        )

    def get_application_conversion_factor(self, element) -> Attribute:
        cfg = element.settings.liming_oae
        return self._attribute(
            element,
            "conversion_factor",
            [
                {
                    "truck_mileage": {
                        "default_value": cfg.delivery_km,
                        "unit": "tkm/tproduct",
                    }
                },
                {
                    "diesel": {
                        "default_value": self.get_application_diesel_gwh_per_t(cfg),
                        "unit": "GWh/tproduct",
                    }
                },
            ],
            None,
            f"Assume {cfg.delivery_km:g} km road delivery. "
            "Marine fuel follows Kowalczyk's inventory with a "
            f"{cfg.cargo_t:g}-t cargo, "
            f"{self._value('marine', 'discharge_t_per_h'):g} t/h discharge and "
            f"{cfg.access_days:g} access/return days. Add "
            f"{cfg.slurry_kwh_per_t:g} kWh/t slurry auxiliaries "
            f"at {cfg.generator_efficiency:.0%} generator "
            "efficiency. Existing diesel is"
            " an energy-equivalent fuel proxy; road freight is charged separately.",
        )

    def get_application_opex(self, element) -> Attribute:
        cfg = element.settings.liming_oae
        return self._attribute(
            element,
            "opex_specific_variable",
            self.get_application_euro_per_t(cfg, element.settings.time.price_year),
            "Euro/tproduct",
            "Intermodal 2023 charter rate divided by daily discharge "
            f"(24 × {self._value('marine', 'discharge_t_per_h'):g} t/h), plus "
            f"{cfg.loading_days:g} loading days and "
            f"{cfg.access_days:g} access days per "
            f"{cfg.cargo_t:g}-t cargo, converted with ECB. "
            "Fuel is charged through diesel. Dedicated slurry-equipment ownership, "
            "extra labour, port fees and variable waiting/weather costs are excluded.",
        )

    def get_application_carbon_intensity(self, element) -> Attribute:
        if element.settings.liming_oae.use_delayed_uptake:
            return element.carbon_intensity_technology.set_data(
                default_value=0,
                unit=DELAYED_LIMING_INTENSITY_UNIT,
                source=SourceInformation(
                    description=(
                        "Set direct credit to zero. The plugin uses the Atlas timing "
                        "shares in the generated config to credit the same gross "
                        "uptake over time in liming_oae_uptake_annual."
                    ),
                    metadata=CWorthyLimingTiming(self.source_path).metadata,
                ),
            )
        return self._attribute(
            element,
            "carbon_intensity_technology",
            -self.get_removal_tco2_per_t(),
            "ton/tproduct",
            "Use 1.5 mol CO2/mol Ca(OH)2 from the Kowalczyk workbook. Multiply "
            "by 44.01/74.1 to obtain 0.89089 tCO2/t dry hydrate. Credit gross "
            "ocean uptake at application and account for operating emissions "
            "and geological storage separately.",
        )

    def get_max_diffusion_rate(self, element) -> Attribute:
        """Set the annual growth proxy for dedicated production capacity."""
        rate = element.settings.liming_oae.rollout_annual_diffusion_rate
        return self._attribute(
            element,
            "max_diffusion_rate",
            rate,
            "1",
            f"Assume {rate:.1%} annual diffusion for OAE lime production. "
            "The default 13% follows Mannhardt's medium category, "
            "as used for baseline electrolysis.",
        )

    def get_capacity_addition_unbounded(self, element, kilns: float) -> Attribute:
        """Normalize the regional nameplate allowance for the native constraint."""
        if kilns == 0:
            return self._attribute(
                element,
                "capacity_addition_unbounded",
                0,
                element.power_unit,
                "No exogenous kiln allowance. Native diffusion from previous "
                "builds and the market share of qualifying prior limestone-reference "
                "capacity remain available.",
            )
        interval = element.model.config.system.interval_between_years
        regional = (
            kilns
            * (interval / 4)
            * self.QUICKLIME_T_PER_KILN_DAY
            / 24
            * self._value("production", "limestone_t_per_t_cao")
        )
        # Native diffusion sums over all model nodes, including ineligible ones.
        # The conversion-technology mask excludes transport edges.
        nodes = element.model.config.system.set_nodes
        return self._attribute(
            element,
            "capacity_addition_unbounded",
            regional / len(nodes),
            element.power_unit,
            f"Assume {kilns:g} dedicated OAE kiln equivalents per four calendar "
            f"years, scaled to the {interval}-year investment interval. The "
            "Peggau PFR benchmark is 300 t quicklime/day per kiln "
            "(https://www.wietersdorfer.com/en/peggau/). Convert to limestone "
            "nameplate using Mitraki's limestone input per tonne of quicklime; "
            "divide by all model nodes. Carmeuse Carbon Hub CPT01's roughly "
            "0.20 Mt/year provides industrial scale context for the assumption.",
        )

    def get_capacity_limit(self, element, *, production: bool = False) -> Attribute:
        cfg = element.settings.liming_oae
        nodes = list(element.model.config.system.set_nodes)
        areas = self.data["areas"].get_area_km2(nodes)
        if production:
            limit = pd.Series(float("inf"), index=areas.index).where(areas > 0, 0.0)
            description = (
                "Production is restricted to coastal model nodes; inland-to-coast lime"
                " trade is not represented."
            )
        else:
            rate = self._value("allowance", "concentration_g_per_m3") * self._value(
                "allowance", "receiving_layer_m"
            )
            limit = (
                areas
                * rate
                * cfg.eligible_area_fraction
                / Constants.HOURS_PER_YEAR
            )
            description = (
                f"Main-territory EEZ area times {rate:g} t dry hydrate/km2/year "
                "and an eligible fraction of "
                f"{cfg.eligible_area_fraction:g}, divided by "
                "8760 hours/year. The annual rate comes from the assumed receiving "
                "depth, concentration and one use per year. The same deployment "
                "proxy applies in all basins."
            )
        first_year = cfg.first_available_year
        if first_year is not None:
            limit = pd.Series(
                {
                    (node, year): value if year >= first_year else 0.0
                    for node, value in limit.items()
                    for year in element.settings.time.years
                }
            ).rename_axis(["node", "year"])
            description += (
                f" Dedicated capacity is available from {first_year}, a shared "
                "OAE comparison assumption. The CINEA Carbon Hub CPT01 factsheet "
                "targets operation at the end of 2031. Strefler et al. "
                "(doi:10.1088/1748-9326/adf12c) assume ocean liming from 2035."
            )
        limit.name = "capacity_limit"
        return element.capacity_limit.set_data(
            df=limit,
            unit="tproduct/h",
            source=SourceInformation(description=description, metadata=self.metadata),
        )

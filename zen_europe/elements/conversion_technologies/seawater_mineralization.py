"""Electrolytic seawater mineralization with atmospheric uptake inside the plant."""

from zen_creator import (
    AssumptionInformation,
    Attribute,
    ConversionTechnology,
)

from zen_europe.datasets.dataset_collections.electrochemical_oae_parameters import (
    ElectrochemicalOaeParameters,
)
from zen_europe.datasets.dataset_collections.technology_diffusion import (
    TechnologyDiffusion,
)


class SeawaterMineralization(ConversionTechnology):
    """Bundled electrolysis, carbonation, acid/effluent treatment and H₂ recovery."""

    name = "seawater_mineralization"

    def __init__(self, model):
        reference = model.settings.electrochemical_oae.reference_carrier
        power_unit = "MW" if reference == "hydrogen" else "tproduct/h"
        super().__init__(model=model, power_unit=power_unit)

    def _parameters(self) -> ElectrochemicalOaeParameters:
        return ElectrochemicalOaeParameters(self.source_path)

    def _set_reference_carrier(self) -> Attribute:
        return Attribute(
            "reference_carrier",
            default_value=[self.settings.electrochemical_oae.reference_carrier],
            element=self,
        )

    def _set_input_carrier(self) -> Attribute:
        return Attribute(
            "input_carrier",
            default_value=["olivine", "electricity", "truck_mileage"],
            element=self,
        )

    def _set_output_carrier(self) -> Attribute:
        return Attribute("output_carrier", default_value=["hydrogen"], element=self)

    def _set_conversion_factor(self) -> Attribute:
        return self._parameters().get_conversion_factor(self)

    def _set_carbon_intensity_technology(self) -> Attribute:
        return self._parameters().get_carbon_intensity(self)

    def _set_capacity_limit(self) -> Attribute:
        return self._parameters().get_capacity_limit(self)

    def _set_max_diffusion_rate(self) -> Attribute:
        if not self.settings.investment.use_diffusion_rates:
            return self.max_diffusion_rate
        investment = self.settings.investment
        rollout = self.settings.electrochemical_oae
        if rollout.regional_rollout_tco2_per_year is None:
            return self.max_diffusion_rate
        if not investment.use_inf_spillover_rate:
            raise ValueError(
                "The shared electrochemical OAE rollout allowance requires "
                "investment.use_inf_spillover_rate: true. Finite spillover adds "
                "local diffusion limits that restrict use of the regional allowance."
            )
        rate = rollout.rollout_annual_diffusion_rate
        if rate is not None:
            return self.max_diffusion_rate.set_data(
                default_value=rate,
                unit="1",
                source=AssumptionInformation(
                    description=f"Assume {rate:.1%} annual diffusion for this scenario."
                ),
            )
        diffusion = TechnologyDiffusion(
            settings=self.settings, source_path=self.source_path
        )
        if rollout.diffusion_proxy == "wind_offshore":
            return diffusion.get_max_diffusion_rate(
                self, proxy_technology="wind_offshore"
            )
        return diffusion.get_max_diffusion_rate(self, proxy_technology="thermal")

    def _set_capacity_addition_unbounded(self) -> Attribute:
        rollout = self.settings.electrochemical_oae.regional_rollout_tco2_per_year
        if not self.settings.investment.use_diffusion_rates or rollout is None:
            return self.capacity_addition_unbounded
        return self._parameters().get_capacity_addition_unbounded(self, rollout)

    def _set_lifetime(self) -> Attribute:
        return self.lifetime.set_data(
            default_value=self.settings.electrochemical_oae.plant_lifetime_years,
            source=AssumptionInformation(description="Assumed aggregate plant life."),
        )

    def _set_capex_specific_conversion(self) -> Attribute:
        return self._parameters().get_capex(self)

    def _set_opex_specific_fixed(self) -> Attribute:
        return self._parameters().get_fixed_opex(self)

    def _set_opex_specific_variable(self) -> Attribute:
        return self.opex_specific_variable.set_data(
            default_value=0,
            unit=f"Euro/{self.energy_unit}",
            source=AssumptionInformation(
                description="Use aggregate fixed O&M and explicit input purchases."
            ),
        )

    def _set_max_load(self) -> Attribute:
        return self._parameters().get_max_load(self)

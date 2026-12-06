"""Assumptions for the optional liming OAE pathway."""

from typing import TYPE_CHECKING, ClassVar

from pydantic import Field
from zen_creator.utils.settings import SettingsCategory

from zen_europe.datasets.datasets.technology.cworthy_liming_timing import (
    CWorthyLimingTiming,
)
from zen_europe.datasets.datasets.technology.kowalczyk_ocean_liming import (
    KowalczykOceanLiming,
)

if TYPE_CHECKING:
    from zen_creator.utils.config import Config

DELAYED_LIMING_PLUGIN = "zen_europe_liming_timing"
DELAYED_LIMING_INTENSITY_UNIT = "zen_europe_liming_plugin_required/tproduct"


class LimingOaeSettings(SettingsCategory):
    """Production, delivery and marine-service assumptions."""

    name: ClassVar[str] = "liming_oae"

    delivery_km: float = Field(default=100, ge=0, allow_inf_nan=False)
    eligible_area_fraction: float = Field(default=1, ge=0, le=1)
    first_available_year: int | None = Field(default=2034, ge=1)
    rollout_kilns_per_four_years: float | None = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    # The historical comparison uses 13%; None uses the calibrated thermal proxy.
    rollout_annual_diffusion_rate: float | None = Field(
        default=0.13, ge=0, allow_inf_nan=False
    )
    production_max_load: float = Field(default=0.95, gt=0, le=1)
    limestone_euro_per_t: float = Field(default=20, ge=0, allow_inf_nan=False)
    water_euro_per_m3: float = Field(default=6, ge=0, allow_inf_nan=False)
    utility_price_year: int = 2025
    cargo_t: float = Field(default=40000, gt=0, allow_inf_nan=False)
    access_days: float = Field(default=1, ge=0, allow_inf_nan=False)
    loading_days: float = Field(default=1, ge=0, allow_inf_nan=False)
    slurry_kwh_per_t: float = Field(default=2, ge=0, allow_inf_nan=False)
    generator_efficiency: float = Field(default=0.4, gt=0, le=1)

    use_delayed_uptake: bool = False

    def apply(self, config: "Config") -> None:
        """Populate the solver config from the same setting as the uptake input."""
        super().apply(config)
        if DELAYED_LIMING_PLUGIN in config.plugins:
            raise ValueError(
                "Select liming timing with settings.liming_oae.use_delayed_uptake "
                "instead of configuring the plugin in the generation YAML."
            )
        if self.use_delayed_uptake:
            config.plugins[DELAYED_LIMING_PLUGIN] = {
                "gross_uptake_tco2_per_t": KowalczykOceanLiming(
                    config.source_path
                ).get_gross_uptake_tco2_per_t(),
                "annual_shares": CWorthyLimingTiming(config.source_path).data.tolist(),
            }
            selected = config.solver.selected_saved_variables
            if selected and "liming_oae_uptake_annual" not in selected:
                config.solver.selected_saved_variables = [
                    *selected,
                    "liming_oae_uptake_annual",
                ]

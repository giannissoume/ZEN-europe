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

    delivery_km: float = Field(
        default=100,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Scenario assumption for road delivery distance from production to "
            "port, in kilometres."
        ),
    )
    eligible_area_fraction: float = Field(
        default=1,
        ge=0,
        le=1,
        description=(
            "Scenario assumption for the share of marine area treated as "
            "eligible for liming application."
        ),
    )
    first_available_year: int | None = Field(
        default=2034,
        ge=1,
        description=(
            "Scenario assumption for the first year liming may be built. None "
            "leaves timing unconstrained. Comparison variants often use 2034, "
            "between the CINEA Carbon Hub CPT01 end-2031 target and Strefler "
            "et al. (2025) ocean-liming uptake from 2035."
        ),
    )
    rollout_kilns_per_four_years: float | None = Field(
        default=None,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Regional kiln equivalents per four years. With diffusion enabled, "
            "zero keeps native growth and shared limestone-market support but adds "
            "no independent kiln allowance. None leaves kiln rollout unconstrained."
        ),
    )
    rollout_annual_diffusion_rate: float = Field(
        default=0.13,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Scenario assumption for liming kiln diffusion when a rollout is "
            "enabled. Default 0.13 is Mannhardt et al. (2024) MEDIUM in "
            "TechnologyDiffusionMannhardt, also used for baseline electrolysis."
        ),
    )
    production_max_load: float = Field(
        default=0.95,
        gt=0,
        le=1,
        description=(
            "Scenario assumption for maximum kiln load factor used with the "
            "liming production package."
        ),
    )
    limestone_euro_per_t: float = Field(
        default=20,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Scenario assumption for the shared kiln-ready limestone import "
            "price used by cement and liming, in utility_price_year euros per "
            "tonne. Informed by Mitraki's 0.02 EUR/kg; the source price year "
            "and delivery boundary are unclear. Not a second charge on top of "
            "cement kiln CAPEX or residual non-limestone VOM."
        ),
    )
    water_euro_per_m3: float = Field(
        default=6,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Scenario assumption for hydration water cost in "
            "utility_price_year euros per cubic metre. Water quantity follows "
            "JRC stoichiometric guidance; this price is a modeling choice."
        ),
    )
    utility_price_year: int = Field(
        default=2025,
        ge=1,
        description=(
            "Money year for limestone_euro_per_t and water_euro_per_m3 before "
            "ECB conversion to the model price year."
        ),
    )
    cargo_t: float = Field(
        default=40000,
        gt=0,
        allow_inf_nan=False,
        description=(
            "Marine cargo size in tonnes used to allocate access, loading and "
            "auxiliary service costs. Default 40000 t is an assumption within "
            "Duret et al. (2026) Section 2.5's 30-55 kt hydrated-lime Panamax "
            "range."
        ),
    )
    access_days: float = Field(
        default=1,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Scenario assumption for access/return days charged per marine cargo."
        ),
    )
    loading_days: float = Field(
        default=1,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Scenario assumption for loading days charged per marine cargo."
        ),
    )
    slurry_kwh_per_t: float = Field(
        default=2,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Scenario assumption for slurry-auxiliary electricity in kWh per "
            "tonne of applied product."
        ),
    )
    generator_efficiency: float = Field(
        default=0.4,
        gt=0,
        le=1,
        description=(
            "Scenario assumption for onboard generator efficiency used to "
            "convert slurry auxiliaries into diesel demand."
        ),
    )

    use_delayed_uptake: bool = Field(
        default=False,
        description=(
            "If true, activate delayed liming uptake accounting from CWorthy "
            "timing and Kowalczyk gross uptake instead of configuring the "
            "plugin in YAML."
        ),
    )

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

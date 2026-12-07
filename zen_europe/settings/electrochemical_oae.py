"""Assumptions for the optional in-plant seawater mineralization pathway."""

from typing import ClassVar, Literal

from pydantic import Field
from zen_creator.utils.settings import SettingsCategory


class ElectrochemicalOaeSettings(SettingsCategory):
    """Rock delivery, plant deployment, monetary basis and discharge accounting."""

    name: ClassVar[str] = "electrochemical_oae"

    reference_carrier: Literal["olivine", "hydrogen"] = "hydrogen"
    delivery_km: float = Field(default=100, ge=0, allow_inf_nan=False)
    first_available_year: int = Field(default=2034, ge=1)
    # None leaves rollout unconstrained. Zero enables diffusion without an allowance.
    regional_rollout_tco2_per_year: float | None = Field(
        default=0, ge=0, allow_inf_nan=False
    )
    # None uses the fitted proxy. Historical variants can specify a fixed rate.
    rollout_annual_diffusion_rate: float | None = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    diffusion_proxy: Literal["thermal", "wind_offshore"] = "thermal"
    plant_lifetime_years: int = Field(default=20, gt=0)
    assumed_cost_year: int = Field(default=2025, ge=1)
    discharge_loss_fraction: float = Field(default=0, ge=0, le=1, allow_inf_nan=False)

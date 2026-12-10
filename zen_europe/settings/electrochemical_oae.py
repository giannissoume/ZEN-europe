"""Assumptions for the optional in-plant seawater mineralization pathway."""

from typing import ClassVar, Literal

from pydantic import Field
from zen_creator.utils.settings import SettingsCategory


class ElectrochemicalOaeSettings(SettingsCategory):
    """Rock delivery, plant deployment, monetary basis and discharge accounting."""

    name: ClassVar[str] = "electrochemical_oae"

    reference_carrier: Literal["olivine", "hydrogen"] = Field(
        default="hydrogen",
        description=(
            "Capacity and conversion reference for seawater mineralization: "
            "olivine input or hydrogen output. Default hydrogen matches the "
            "shared-market comparison variants."
        ),
    )
    delivery_km: float = Field(
        default=100,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Scenario assumption for road delivery distance of olivine to the "
            "plant, in kilometres."
        ),
    )
    first_available_year: int = Field(
        default=2034,
        ge=1,
        description=(
            "Scenario assumption for the first year coastal plants may be built. "
            "Comparison variants often align this with liming at 2034; Chen et "
            "al. discuss an earlier first-of-a-kind construction context."
        ),
    )
    regional_rollout_tco2_per_year: float | None = Field(
        default=0,
        ge=0,
        allow_inf_nan=False,
        description=(
            "Regional CO2-removal allowance per year used to size capacity "
            "addition. None leaves rollout unconstrained. Zero enables "
            "diffusion without a dedicated allowance. The documented one-plant "
            "sensitivity uses Chen et al.'s 100,000 tCO2/year design."
        ),
    )
    plant_lifetime_years: int = Field(
        default=20,
        gt=0,
        description=(
            "Scenario assumption for seawater-mineralization plant lifetime in "
            "years."
        ),
    )
    assumed_cost_year: int = Field(
        default=2025,
        ge=1,
        description=(
            "Money year assigned to Chen et al.'s first-of-a-kind cost estimate "
            "before ECB conversion to the model price year."
        ),
    )
    discharge_loss_fraction: float = Field(
        default=0,
        ge=0,
        le=1,
        allow_inf_nan=False,
        description=(
            "Scenario assumption for the fraction of alkalinity credit lost at "
            "discharge. Default 0 is a ZEN-Europe modeling choice, not a "
            "measured site value or an Isometric protocol default."
        ),
    )

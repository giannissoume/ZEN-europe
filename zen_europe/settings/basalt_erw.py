"""Configurable delivery and land-allowance assumptions for basalt_erw."""

from typing import TYPE_CHECKING, ClassVar

from pydantic import Field
from zen_creator.utils.settings import SettingsCategory

from zen_europe.datasets.datasets.technology.cobo_field_weathering import (
    CoboFieldWeathering,
)

if TYPE_CHECKING:
    from zen_creator.utils.config import Config

DELAYED_ERW_PLUGIN = "zen_europe_erw_timing"
DELAYED_INTENSITY_UNIT = "zen_europe_erw_plugin_required/tproduct"


class BasaltErwSettings(SettingsCategory):
    """Delivery and deployment assumptions; source values stay in datasets."""

    name: ClassVar[str] = "basalt_erw"

    delivery_km: float = Field(default=100, ge=0, allow_inf_nan=False)
    eligible_arable_fraction: float = Field(default=1, ge=0, le=1)
    # Deployment proxy motivated by Dupla et al.; not physical soil capacity.
    application_t_per_ha_year: float = Field(default=20, ge=0, allow_inf_nan=False)

    use_delayed_removal: bool = False

    def apply(self, config: "Config") -> None:
        """Activate delayed solver accounting from the same setting as the inputs."""
        super().apply(config)
        if DELAYED_ERW_PLUGIN in config.plugins:
            raise ValueError(
                "Select ERW timing with settings.basalt_erw.use_delayed_removal "
                "instead of configuring the plugin in the generation YAML."
            )
        if self.use_delayed_removal:
            config.plugins[DELAYED_ERW_PLUGIN] = {
                "removal_potential": CoboFieldWeathering.REMOVAL_POTENTIAL,
                "annual_fraction": CoboFieldWeathering.ANNUAL_FRACTION,
            }
            selected = config.solver.selected_saved_variables
            if selected and "basalt_removal_annual" not in selected:
                config.solver.selected_saved_variables = [
                    *selected,
                    "basalt_removal_annual",
                ]

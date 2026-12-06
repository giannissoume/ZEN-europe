"""Configure delayed basalt weathering and calculate its uptake coefficients."""

import numpy as np
from pydantic import Field
from zen_garden.config import ConfigBase
from zen_garden.model.component_types.variable import GenericVariable

PLUGIN_NAME = "zen_europe_erw_timing"


class Config(ConfigBase):
    """Source-derived coefficients written by ZEN-Europe."""

    removal_potential: float = Field(gt=0, allow_inf_nan=False)
    annual_fraction: float = Field(gt=0, lt=1)


class BasaltRemovalAnnual(GenericVariable):
    """Positive block-average CO₂ removal in the model's emissions unit."""

    name = "basalt_removal_annual"
    indices = ["set_years"]
    doc = (
        "Block-average annual CO2 removal from prior calendar-year basalt application."
    )
    unit_category = {"emissions": 1}

    @classmethod
    def get_bounds(cls, model_constructor, index_sets):
        """Allow nonnegative annual uptake."""
        return 0.0, np.inf


def uptake_coefficients(blocks: list[range], config: dict) -> list[list[float]]:
    """Map each block's annual application to average annual uptake by block."""
    potential = config["removal_potential"]
    fraction = config["annual_fraction"]
    return [
        [
            sum(
                potential * fraction * (1 - fraction) ** (year - source - 1)
                for year in target
                for source in application
                if source < year
            )
            / len(target)
            for application in blocks
        ]
        for target in blocks
    ]

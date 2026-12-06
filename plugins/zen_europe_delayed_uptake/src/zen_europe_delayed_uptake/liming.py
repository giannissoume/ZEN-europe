"""Configure delayed liming uptake and apply the signed Atlas timing shares."""

from math import isclose

import numpy as np
from pydantic import Field, FiniteFloat, field_validator
from zen_garden.config import ConfigBase
from zen_garden.model.component_types.variable import GenericVariable

PLUGIN_NAME = "zen_europe_liming_timing"


class Config(ConfigBase):
    """The existing gross credit and signed Atlas timing shares."""

    gross_uptake_tco2_per_t: float = Field(gt=0, allow_inf_nan=False)
    annual_shares: list[FiniteFloat] = Field(min_length=16, max_length=16)

    @field_validator("annual_shares")
    @classmethod
    def validate_shares(cls, shares):
        """Require the calendar offsets to account for one full gross credit."""
        if not isclose(sum(shares), 1, rel_tol=0, abs_tol=1e-12):
            raise ValueError("Liming uptake shares must sum to one.")
        return shares


class LimingUptakeAnnual(GenericVariable):
    """Signed block-average gross liming uptake in the emissions unit."""

    name = "liming_oae_uptake_annual"
    indices = ["set_years"]
    doc = "Block-average signed gross ocean CO2 uptake from dry hydrate application."
    unit_category = {"emissions": 1}

    @classmethod
    def get_bounds(cls, model_constructor, index_sets):
        """Keep signed net uptake for curves with a reversal."""
        return -np.inf, np.inf


def uptake_coefficients(blocks: list[range], config: dict) -> list[list[float]]:
    """Map each block's annual spreading rate to average annual uptake shares."""
    annual_shares = [
        config["gross_uptake_tco2_per_t"] * share for share in config["annual_shares"]
    ]
    return [
        [
            sum(
                annual_shares[year - source]
                for year in target
                for source in application
                if 0 <= year - source < len(annual_shares)
            )
            / len(target)
            for application in blocks
        ]
        for target in blocks
    ]

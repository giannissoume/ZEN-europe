"""Liming ocean alkalinity enhancement sector."""

from zen_creator import Sector

from zen_europe.elements.carriers.hydrated_lime import HydratedLime
from zen_europe.elements.carriers.hydrated_lime_for_application import (
    HydratedLimeForApplication,
)
from zen_europe.elements.conversion_technologies.lime_ocean_application import (
    LimeOceanApplication,
)
from zen_europe.elements.conversion_technologies.lime_production_ccs import (
    LimeProductionCCS,
)
from zen_europe.elements.conversion_technologies.lime_to_application import (
    LimeToApplication,
)


class LimingOaeSector(Sector):
    """Use cement-owned limestone for production with capture and application."""

    name = "liming_oae"
    required_sectors = [
        "cement",
        "electricity",
        "gas",
        "carbon",
        "truck_transport",
        "passenger_transport",
    ]

    def __init__(self) -> None:
        super().__init__()
        self.elements = [
            HydratedLime,
            LimeProductionCCS,
            HydratedLimeForApplication,
            LimeToApplication,
            LimeOceanApplication,
        ]

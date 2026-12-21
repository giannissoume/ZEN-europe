from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, cast

import pandas as pd

from zen_europe.datasets.datasets.carrier.material_economics import MaterialEconomics
from zen_europe.utils.constants import Constants
from zen_europe.utils.utils import (
    calculate_capacity_addition_from_cumulative,
    format_capacity_existing,
)

if TYPE_CHECKING:
    from pathlib import Path

    from zen_creator import Carrier, Dataset


from zen_creator import (
    Attribute,
    ConversionTechnology,
    DatasetCollection,
    RetrofittingTechnology,
)
from zen_creator.utils.attribute import SourceInformation

from zen_europe.datasets.datasets.carrier.aidres import Aidres
from zen_europe.datasets.datasets.carrier.british_geological_survey import (
    BritishGeologicalSurvey,
)
from zen_europe.datasets.datasets.technology.cement_limestone_reference import (
    LIMESTONE_BASIS_SOURCES,
    LIMESTONE_T_PER_T_CLINKER,
)
from zen_europe.datasets.datasets.technology.ecra_technology_papers import (
    ECRATechnologyPapers,
)


class ClinkerData(DatasetCollection):
    """Extracting clinker data data."""

    name = "clinker_data"

    def __init__(self, source_path: Path | str):
        super().__init__(source_path=source_path)

    def _get_data(self) -> Dict[str, Dataset[Any]]:
        """Load all available data sources."""

        if self.source_path is None:
            raise ValueError("source_path must be set to load the dataset collection.")

        return {
            "aidres": Aidres(self.source_path),
            "british_geological_survey": BritishGeologicalSurvey(self.source_path),
            "material_economics": MaterialEconomics(self.source_path),
            "ecra_technology_papers": ECRATechnologyPapers(self.source_path),
        }

    def _calculate_clinker_demand(self, element: Carrier) -> pd.DataFrame:
        """
        Calculate the clinker demand for the given element.

        This function retrieves the clinker demand data for the specified element.
        It first attempts to get the demand from the Aidres dataset. If the demand
        data is not available in Aidres, it falls back to using data from the
        British Geological Survey (BGS) dataset.

        Args:
            element (Carrier): The carrier for which to calculate clinker demand.

        Returns:
            pd.DataFrame: The clinker demand data.
        """
        aidres_dataset = cast(Aidres, self.data["aidres"])
        data = aidres_dataset.get_demand(element)
        bgs_dataset = cast(
            BritishGeologicalSurvey, self.data["british_geological_survey"]
        )

        missing_countries = pd.Index(element.model.config.system.set_nodes).difference(
            data.index
        )

        for country in missing_countries:
            data.loc[country] = bgs_dataset.get_manual_cement_demand(country)

        data = data.sort_index() / 8.76 * aidres_dataset.get_CEM2_clinker_ratio()

        data.index.name = "node"
        return data

    def get_clinker_demand(self, element: Carrier) -> Attribute:
        """
        Get the demand for clinker.

        This function retrieves the clinker demand data for the specified element.
        """
        data = self._calculate_clinker_demand(element)

        source = SourceInformation(
            description=(
                "Clinker demand data is derived from the Aidres dataset, which "
                "provides demand data for various industrial sectors. For countries "
                "not covered in the Aidres dataset,  cement demand data from the "
                "British Geological Survey is used."
            ),
            metadata=self.metadata,
        )
        return element.demand.set_data(
            source=source,
            df=data,
            unit="tproduct/h",
        )

    def get_conversion_factor_cement_kiln(
        self, element: ConversionTechnology
    ) -> Attribute:
        """
        Get the conversion factor for cement.

        This function retrieves the cement conversion factor data for the specified
        element.

        The reference cement fuel is hard coal, which can be substituted by other fuels
        in the model.
        """
        attr = element.conversion_factor
        aidres_dataset = cast(Aidres, self.data["aidres"])
        me_dataset = cast(MaterialEconomics, self.data["material_economics"])
        cement_to_clinker = aidres_dataset.get_CEM2_clinker_ratio()
        fuel_consumption_kiln = me_dataset.get_fuel_consumption_cement_kiln()
        cf = [
            {
                "clinker": {
                    "default_value": 1 / LIMESTONE_T_PER_T_CLINKER,
                    "unit": "tproduct/tproduct",
                }
            },
            {
                "electricity": {
                    "default_value": (
                        0.29
                        / (Constants.GJ_PER_MWH * 1000)
                        / cement_to_clinker
                        / LIMESTONE_T_PER_T_CLINKER
                    ),
                    "unit": "GWh/tproduct",
                }
            },
            {
                "fuel_for_cement": {
                    "default_value": (
                        fuel_consumption_kiln
                        / (Constants.GJ_PER_MWH * 1000)
                        / LIMESTONE_T_PER_T_CLINKER
                    ),
                    "unit": "GWh/tproduct",
                }
            },
        ]
        attr.set_data(
            default_value=cf,
            source=SourceInformation(
                description=(
                    "The conversion factor of cement kilns is "
                    "derived from a fuel consumption of 3.7 GJ per ton of "
                    "clinker  (Material Economics) and an "
                    "electricity consumption of 0.29 GJ per ton of cement (AIDRES), "
                    "rescaled to a clinker basis via the AIDRES "
                    "clinker-to-cement ratio of 0.70. Each t clinker uses "
                    "1.60 t raw meal (CEMCAP D4.6 Table 3.1; Voldsund et al. 2019, "
                    "Table 1) times its 0.78 "
                    "carbonate fraction (CEMCAP D4.2) as a limestone proxy "
                    "with no grade adjustment. All flows are per tonne limestone."
                    " The reference cement fuel is hard coal, which can be substituted "
                    "by other fuels in the model ('<x>_to_cement_fuel')."
                ),
                metadata={**self.metadata, **LIMESTONE_BASIS_SOURCES},
            ),
        )
        return attr

    def get_carbon_intensity_cement_kiln(
        self, element: ConversionTechnology
    ) -> Attribute:
        """Process emissions per tonne of limestone reference flow."""
        material_economics = cast(MaterialEconomics, self.data["material_economics"])
        return element.carbon_intensity_technology.set_data(
            default_value=(
                material_economics.PROCESS_CO2_T_PER_T_CLINKER
                / LIMESTONE_T_PER_T_CLINKER
            ),
            unit="ton/tproduct",
            source=SourceInformation(
                description=(
                    "Material Economics process emissions per tonne clinker, "
                    "expressed per tonne limestone input. The carbonate proxy "
                    "does not change the process-emissions inventory."
                ),
                metadata={
                    material_economics.name: material_economics.metadata,
                    **LIMESTONE_BASIS_SOURCES,
                },
            ),
        )

    def get_retrofit_flow_coupling_factor(
        self, element: RetrofittingTechnology
    ) -> Attribute:
        """
        Get the retrofit flow coupling factor for cement fuel.

        The factor limits the fuel a cement fuel technology supplies to the share of
        the kiln fuel demand that this fuel can cover at most. It is therefore the
        product of the substitution share and the kiln fuel intensity, expressed
        per tonne of the base technology's reference flow (limestone input).
        """
        attr = element.retrofit_flow_coupling_factor
        me_dataset = cast(MaterialEconomics, self.data["material_economics"])
        ecra_dataset = cast(ECRATechnologyPapers, self.data["ecra_technology_papers"])
        fuel_consumption_kiln = me_dataset.get_fuel_consumption_cement_kiln()
        substitution_potential = ecra_dataset.get_substitution_potential(element.name)
        attr.set_data(
            default_value=(
                substitution_potential
                * fuel_consumption_kiln
                / (Constants.GJ_PER_MWH * 1000)
                / LIMESTONE_T_PER_T_CLINKER
            ),
            unit="GWh/tproduct",
            source=SourceInformation(
                description=(
                    "The retrofit flow coupling factor of cement fuel technologies is "
                    "the product of the substitution potential of the fuel "
                    f"({substitution_potential:.0%} of the kiln fuel demand, ECRA "
                    "(2022), Technology Papers 2022) and the fuel consumption of the "
                    "cement kiln of 3.7 GJ per ton of clinker (Material Economics "
                    "(2019), 'Industrial Transformation 2050'), divided by the "
                    "1.248 tonnes limestone input per tonne clinker."
                ),
                metadata={**self.metadata, **LIMESTONE_BASIS_SOURCES},
            ),
        )
        return attr

    def get_capacity_existing_cement_fuel(
        self, element: ConversionTechnology
    ) -> Attribute:
        """
        Get the existing capacity for cement fuel.

        This function retrieves the existing capacity data for cement fuel technologies.
        """
        attr = element.capacity_existing
        aidres_dataset = cast(Aidres, self.data["aidres"])
        me_dataset = cast(MaterialEconomics, self.data["material_economics"])
        share = aidres_dataset.get_share_capacity_existing_cement_fuel()
        assert element.name in share, (
            f"Existing capacity share for {element.name} not found."
        )
        clinker_element = element.model.carriers["clinker"]
        clinker_demand = self._calculate_clinker_demand(clinker_element)
        clinker2fuel = me_dataset.get_fuel_consumption_cement_kiln() / 3600  # GWh/t
        clinker_demand = clinker_demand.rename(
            {"demand": element.settings.time.reference_year - 1}, axis=1
        )
        clinker_demand *= clinker2fuel * share[element.name]
        capacity_addition = calculate_capacity_addition_from_cumulative(
            clinker_demand, element
        )
        capacity_existing = format_capacity_existing(capacity_addition)
        attr.set_data(
            df=capacity_existing,
            unit="GW",
            source=SourceInformation(
                description=(
                    "The existing capacity for cement fuel technologies is mainly "
                    "derived from the Aidres dataset, which provides "
                    "data on existing capacities for various industrial sectors."
                ),
                metadata=self.metadata,
            ),
        )
        return attr

"""Lossless allocation of hydrated lime to marine application."""

from zen_creator import AssumptionInformation, Attribute, ConversionTechnology


class LimeToApplication(ConversionTechnology):
    """Transfer dry hydrate between the production and marine-service carriers."""

    name = "lime_to_application"

    def __init__(self, model, power_unit: str = "tproduct/h"):
        super().__init__(model=model, power_unit=power_unit)

    def _set_reference_carrier(self) -> Attribute:
        return Attribute(
            "reference_carrier",
            default_value=["hydrated_lime_for_application"],
            element=self,
        )

    def _set_input_carrier(self) -> Attribute:
        return Attribute("input_carrier", default_value=["hydrated_lime"], element=self)

    def _set_output_carrier(self) -> Attribute:
        return Attribute(
            "output_carrier",
            default_value=["hydrated_lime_for_application"],
            element=self,
        )

    def _set_conversion_factor(self) -> Attribute:
        return self.conversion_factor.set_data(
            default_value=[
                {"hydrated_lime": {"default_value": 1, "unit": "tproduct/tproduct"}}
            ],
            source=AssumptionInformation(
                description=(
                    "Transfer hydrate one-to-one with zero cost, energy use or carbon "
                    "credit. Reference the downstream carrier to keep allocation "
                    "capacity and marine service outside kiln diffusion."
                )
            ),
        )

    def _set_lifetime(self) -> Attribute:
        return self.lifetime.set_data(
            default_value=100,
            source=AssumptionInformation(
                description="Bookkeeping lifetime, matching the marine service."
            ),
        )

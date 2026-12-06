"""Closed carrier for hydrated lime allocated to marine application."""

from zen_creator import AssumptionInformation, Attribute, Carrier


class HydratedLimeForApplication(Carrier):
    """Allocation output with no trade and no storage technology."""

    name = "hydrated_lime_for_application"

    def __init__(self, model, power_unit: str = "tproduct/h"):
        super().__init__(model=model, power_unit=power_unit)

    def _set_availability_import_yearly(self) -> Attribute:
        """Close the annual import boundary as well as the default hourly one."""
        return self.availability_import_yearly.set_data(
            default_value=0,
            source=AssumptionInformation(
                description="Only lossless allocation supplies marine-use hydrate."
            ),
        )

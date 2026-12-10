"""Purchased kiln-ready limestone."""

from zen_creator import AssumptionInformation, Attribute, Carrier

from zen_europe.datasets.datasets.financial.ECB import ECBInflation
from zen_europe.datasets.datasets.technology.mitraki_lime_production import (
    MitrakiLimeProduction,
)


class Limestone(Carrier):
    """Purchased kiln-ready limestone."""

    name = "limestone"

    def __init__(self, model, power_unit: str = "tproduct/h"):
        super().__init__(model=model, power_unit=power_unit)

    def _set_availability_import(self) -> Attribute:
        """Set the purchased-supply boundary."""
        return self.availability_import.set_data(
            default_value=float("inf"),
            unit=self.power_unit,
            source=AssumptionInformation(
                description=(
                    "Unlimited kiln-ready purchased limestone; no quarry resource"
                    " constraint."
                )
            ),
        )

    def _set_carbon_intensity_carrier_import(self) -> Attribute:
        """No upstream inventory is charged on this carrier."""
        return self.carbon_intensity_carrier_import.set_data(
            default_value=0,
            unit="ton/tproduct",
            source=AssumptionInformation(
                description=(
                    "Upstream quarry/preparation emissions are outside the limestone"
                    " procurement boundary."
                )
            ),
        )

    def _set_price_import(self) -> Attribute:
        """Price the shared carrier once, without loading marine-service datasets."""
        cfg = self.settings.liming_oae
        ecb = ECBInflation(self.source_path)
        inflation = ecb.get_inflation_rate(
            cfg.utility_price_year, self.settings.time.price_year
        )
        return self.price_import.set_data(
            default_value=cfg.limestone_euro_per_t * inflation,
            unit="Euro/tproduct",
            source=AssumptionInformation(
                description=(
                    "Shared cement and liming scenario assumption: the existing "
                    f"liming procurement price of {cfg.limestone_euro_per_t:g} "
                    f"EUR{cfg.utility_price_year}/t, adjusted to the model price "
                    "year. Mitraki reports 0.02 EUR/kg; the price year and delivery "
                    "boundary are unclear. Cormos (2022), Fuel 320, 123907, Table 4 "
                    "is a cement-model precedent, not a second charge. No separate "
                    "quarry, preparation or quarry-to-plant freight inventory."
                ),
                metadata={
                    "lime production": MitrakiLimeProduction(self.source_path).metadata,
                    "price-year conversion": ecb.metadata,
                },
            ),
        )

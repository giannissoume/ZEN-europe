"""Compare limestone-reference kiln and retrofits with the original clinker basis."""

import pandas as pd
import pytest
from zen_creator import Attribute, Model

from zen_europe.datasets.datasets.financial.ECB import ECBInflation
from zen_europe.elements.carriers.clinker import Clinker
from zen_europe.elements.conversion_technologies.biochar_to_hard_coal import (
    BiocharToHardCoal,
)
from zen_europe.elements.conversion_technologies.cement_kiln import CementKiln
from zen_europe.elements.retrofitting_technologies.biomass_to_cement_fuel import (
    BiomassToCementFuel,
)
from zen_europe.elements.retrofitting_technologies.cement_post_comb import (
    CementPostComb,
)
from zen_europe.elements.retrofitting_technologies.coal_to_cement_fuel import (
    CoalToCementFuel,
)
from zen_europe.elements.retrofitting_technologies.hydrogen_to_cement_fuel import (
    HydrogenToCementFuel,
)
from zen_europe.elements.retrofitting_technologies.waste_to_cement_fuel import (
    WasteToCementFuel,
)

# Independent source values, not the implementation's constants.
LIMESTONE_FOR_ONE_CLINKER = 1.248
OLD_FUEL_GWH_PER_CLINKER = 3.7 / 3600


def _factors(technology):
    return {
        carrier: factor
        for entry in technology.conversion_factor.default_value
        for carrier, factor in entry.items()
    }


def _scalar(attribute: Attribute) -> float:
    value = attribute.default_value
    assert isinstance(value, (int, float))
    return value


def test_kiln_throughput_and_emissions_for_one_tonne_clinker(model: Model) -> None:
    kiln = CementKiln(model)
    assert kiln.reference_carrier.default_value == ["limestone"]
    inputs = kiln.input_carrier.default_value
    assert isinstance(inputs, list)
    assert set(inputs) == {"limestone", "electricity", "fuel_for_cement"}
    assert kiln.output_carrier.default_value == ["clinker"]
    factors = _factors(kiln)
    assert {c: f["unit"] for c, f in factors.items()} == {
        "clinker": "tproduct/tproduct",
        "electricity": "GWh/tproduct",
        "fuel_for_cement": "GWh/tproduct",
    }
    assert {
        c: f["default_value"] * LIMESTONE_FOR_ONE_CLINKER for c, f in factors.items()
    } == pytest.approx(
        {
            "clinker": 1,
            "electricity": 0.29 / 3600 / 0.70,
            "fuel_for_cement": OLD_FUEL_GWH_PER_CLINKER,
        }
    )
    intensity = kiln.carbon_intensity_technology
    assert intensity.unit == "ton/tproduct"
    assert _scalar(intensity) * LIMESTONE_FOR_ONE_CLINKER == pytest.approx(0.54)
    assert intensity.sources[-1].description.startswith(
        "Material Economics process emissions per tonne clinker"
    )


@pytest.mark.parametrize("price_year", [2014, 2025])
def test_clinker_equivalent_kiln_costs(model: Model, price_year: int) -> None:
    model.settings.time.price_year = price_year
    kiln = CementKiln(model)
    inflation = ECBInflation(model.source_path).get_inflation_rate(2014, price_year)
    limestone_nameplate = 120.65 * LIMESTONE_FOR_ONE_CLINKER
    assert _scalar(
        kiln.capex_specific_conversion
    ) * limestone_nameplate == pytest.approx(204e6 * inflation)
    assert _scalar(kiln.opex_specific_fixed) * limestone_nameplate == pytest.approx(
        ((0.025 + 0.02) * 204e6 + 100 * 60000) * inflation
    )
    original_vom = 6.875 * inflation
    credited = 5 * (4.20 / 9.20) * inflation
    residual = _scalar(kiln.opex_specific_variable) * LIMESTONE_FOR_ONE_CLINKER
    assert original_vom - residual == pytest.approx(credited, rel=1e-13)
    assert 0 < credited < 5 * inflation < original_vom


def test_kiln_retains_zero_initial_capacity_and_no_diffusion_limit(model: Model):
    kiln = CementKiln(model)
    for capacity in (kiln.capacity_existing, kiln.capacity_investment_existing):
        assert capacity.default_value == 0
        assert capacity.df is None
        assert capacity.unit == "tproduct/h"
    assert kiln.max_diffusion_rate.default_value == float("inf")
    assert kiln.lifetime.default_value == 25
    assert kiln.max_load.default_value == 1


@pytest.mark.parametrize(
    "cls,feed,substitution,input_per_output,existing_share",
    [
        (CoalToCementFuel, "hard_coal", 1.0, 1.0, 0.54),
        (WasteToCementFuel, "waste", 0.65, 2.46 / 2.13, 0.30),
        (BiomassToCementFuel, "biomass", 0.40, 2.77 / 2.13, 0.16),
        (HydrogenToCementFuel, "hydrogen", 0.10, 2.46 / 2.13, 0.0),
    ],
)
def test_fuel_retrofit_bounds_and_initial_capacity(
    model: Model, cls, feed, substitution, input_per_output, existing_share
) -> None:
    model.config.system.set_nodes = ["DE"]
    model.add_element(CementKiln)
    model.add_element(Clinker)
    retrofit = cls(model)
    assert retrofit.reference_carrier.default_value == ["fuel_for_cement"]
    coupling = retrofit.retrofit_flow_coupling_factor
    assert coupling.base_technology == "cement_kiln"
    assert coupling.unit == "GWh/tproduct"
    # ZEN-garden bounds retrofit reference flow by coupling * base reference flow.
    fuel_bound = coupling.default_value * LIMESTONE_FOR_ONE_CLINKER
    assert fuel_bound == pytest.approx(substitution * OLD_FUEL_GWH_PER_CLINKER)
    assert _factors(retrofit)[feed]["default_value"] == pytest.approx(input_per_output)
    capacity = retrofit.capacity_existing
    assert capacity.unit == "GW"
    demands = model.carriers["clinker"].demand.df
    assert isinstance(demands, pd.DataFrame)
    demand = demands.at["DE", "demand"]
    assert isinstance(demand, float)
    assert capacity.df.sum() == pytest.approx(
        demand * OLD_FUEL_GWH_PER_CLINKER * existing_share
    )


def test_coal_substitution_preserves_biochar_fuel_requirement(model: Model) -> None:
    biochar = BiocharToHardCoal(model)
    coal = CoalToCementFuel(model)
    kiln = CementKiln(model)
    assert biochar.reference_carrier.default_value == ["hard_coal"]
    chain = (
        _factors(kiln)["fuel_for_cement"]["default_value"]
        * _factors(coal)["hard_coal"]["default_value"]
        * _factors(biochar)["biochar"]["default_value"]
    )
    assert chain * LIMESTONE_FOR_ONE_CLINKER == pytest.approx(OLD_FUEL_GWH_PER_CLINKER)


def test_ccs_bound_is_unchanged_per_clinker_not_per_limestone(model: Model) -> None:
    ccs = CementPostComb(model)
    assert ccs.reference_carrier.default_value == ["carbon"]
    coupling = ccs.retrofit_flow_coupling_factor
    assert coupling.base_technology == "cement_kiln"
    assert coupling.unit == "tCO2/tproduct"
    captured_per_clinker = _scalar(coupling) * LIMESTONE_FOR_ONE_CLINKER
    assert captured_per_clinker == pytest.approx(0.54 * 0.9)
    factors = _factors(ccs)
    assert {c: v["default_value"] for c, v in factors.items()} == pytest.approx(
        {"electricity": 0.025, "fuel_for_cement": 0.833, "district_heat": 1.65}
    )
    assert all(f["unit"] == "GWh/kilotCO2" for f in factors.values())
    assert ccs.capacity_existing.unit == "tCO2/h"

"""Extract annual seawater mineralization metrics and ZEN-garden 3.4.0 diffusion."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pint
import xarray as xr

PLANT = "seawater_mineralization"
# Chen design at 90% load and 8,760 hours per year.
PLANT_CAPACITY = {
    "olivine": (150_000 / (8760 * 0.90), "tproduct/h"),
    "hydrogen": (2800 * 33.3 / (8760 * 0.90), "MW"),
}
POWER = {"set_capacity_types": "power"}
YEAR = "set_years"
TECH = "set_technologies"
LOCATION = "set_location"
OPERATION = "set_time_steps_operation"


def diffusion(variables, parameters, system, references, tech):
    """Reconstruct each term of constraint_technology_diffusion_limit_total.

    The values are in the model's base units, per investment period. The solver's
    conversion set already includes its retrofitting subset.
    """
    reference = references[tech]
    nodes = system["set_nodes"]
    interval = system["interval_between_years"]
    addition = (
        variables.capacity_addition.sel({TECH: tech, LOCATION: nodes, **POWER})
        .sum(LOCATION)
        .to_series()
    )
    depreciation = parameters.knowledge_depreciation_rate.item()
    existing = parameters.capacity_existing.sel({TECH: tech, LOCATION: nodes, **POWER})
    remaining = parameters.lifetime_existing.sel({TECH: tech, LOCATION: nodes})
    lifetime = parameters.lifetime.sel({TECH: tech}).item()
    years_from_start = interval * (variables[YEAR] - addition.index[0])
    existing_weight = (
        (1 - depreciation) ** (years_from_start - 1 + lifetime - remaining)
    ).where(lifetime >= remaining - years_from_start, 0)
    annual_rate = parameters.max_diffusion_rate.sel({TECH: tech}).to_series()
    active = np.isfinite(annual_rate)
    rate = (1 + annual_rate.where(active)) ** interval - 1
    terms = pd.DataFrame({"new_capacity": addition})
    terms["explicit_allowance"] = parameters.capacity_addition_unbounded.sel(
        {TECH: tech}
    ).item() * len(nodes)
    terms["existing_knowledge"] = (existing * existing_weight).sum(
        [LOCATION, "set_technologies_existing"]
    ).to_series() * rate
    terms["earlier_builds"] = rate * pd.Series(
        {
            year: sum(
                addition[prior] * (1 - depreciation) ** (interval * (year - 1 - prior))
                for prior in addition.index
                if prior < year
            )
            for year in addition.index
        }
    )

    market_share = parameters.market_share_unbounded.item()
    for donor in system["set_conversion_technologies"]:
        if donor != tech and references[donor] == reference:
            terms[f"donor_{donor}"] = market_share * (
                variables.capacity_previous.sel({TECH: donor, LOCATION: nodes, **POWER})
                .sum(LOCATION)
                .to_series()
            )

    # ZEN-garden omits the regional constraint for infinite diffusion rates.
    # Mask all bound terms, but keep the solved additions in those periods.
    contributions = terms.drop(columns="new_capacity").where(active, axis=0)
    terms[contributions.columns] = contributions
    terms["ceiling"] = contributions.sum(axis=1, min_count=1)
    terms["headroom"] = terms["ceiling"] - terms["new_capacity"]
    terms.index = pd.Index(
        system["reference_year"] + interval * terms.index, name="year"
    )
    return terms


def extract(result: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return annual country metrics and a regional diffusion budget in plants."""
    system = json.loads((result / "system.json").read_text())
    if system["use_rolling_horizon"]:
        raise ValueError("Use a result from a single optimization of the full horizon.")
    steps = json.loads((result / "dict_all_sequence_time_steps.json").read_text())[
        "time_steps_year2operation"
    ]
    units = pint.UnitRegistry()
    units.load_definitions(str(result / "unit_definitions.txt"))
    with (
        xr.open_dataset(result / "variables.nc") as variables,
        xr.open_dataset(result / "parameters.nc") as parameters,
        pd.HDFStore(result / "variables_units.h5", mode="r") as saved_units,
        pd.HDFStore(result / "sets.h5", mode="r") as sets,
    ):
        references = sets["set_reference_carriers"].groupby(level=0, sort=False).first()
        plant_size, plant_unit = PLANT_CAPACITY[references[PLANT]]
        capacity_unit = saved_units["capacity_addition"].loc[(PLANT, "power")]
        plants_per_unit = units.Quantity(1, capacity_unit).to(plant_unit).m / plant_size
        nodes = system["set_nodes"]
        per_country = (
            variables.capacity_addition.sel(
                {TECH: PLANT, LOCATION: nodes, **POWER}
            ).fillna(0)
            * plants_per_unit
        )

        flow_rates = {}
        for direction, carrier, target, label in (
            ("input", "olivine", "tproduct/hour", "olivine_t"),
            ("output", "hydrogen", "MW", "hydrogen_mwh"),
        ):
            name = f"flow_conversion_{direction}"
            scale = units.Quantity(1, saved_units[name].loc[(PLANT, carrier)]).to(
                target
            )
            flow_rates[label] = (
                variables[name]
                .sel(
                    {
                        "set_conversion_technologies": PLANT,
                        f"set_{direction}_carriers": carrier,
                        "set_nodes": nodes,
                    }
                )
                .rename({"set_nodes": LOCATION})
                * scale.m
            )

        name = "carbon_emissions_technology"
        tonne_per_hour = (
            units.Quantity(1, saved_units[name].loc[PLANT]).to("ton/hour").m
        )
        flow_rates["credited_removal_tco2"] = -tonne_per_hour * variables[name].sel(
            {TECH: PLANT, LOCATION: nodes}
        )

        annual = []
        duration = parameters["time_steps_operation_duration"]
        for index in per_country[YEAR].values:
            year = (
                system["reference_year"] + int(index) * system["interval_between_years"]
            )
            operations = {OPERATION: steps[str(index)]}
            hours = duration.sel(operations)
            totals = {
                label: (rate.sel(operations).fillna(0) * hours).sum(OPERATION).values
                for label, rate in flow_rates.items()
            }
            annual.append(
                pd.DataFrame(
                    {
                        "year": year,
                        "node": nodes,
                        "new_capacity_plants": per_country.sel({YEAR: index}).values,
                        **totals,
                    }
                )
            )

        budget = diffusion(variables, parameters, system, references, PLANT)
    return pd.concat(annual, ignore_index=True), (budget * plants_per_unit).add_suffix(
        "_plants"
    )


def main():
    """Write the country-year metrics and regional diffusion budget as CSV."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="Folder containing variables.nc.")
    parser.add_argument("output", type=Path, help="Directory for the two CSV outputs.")
    args = parser.parse_args()
    annual, budget = extract(args.result)
    args.output.mkdir(parents=True, exist_ok=True)
    annual.to_csv(args.output / "annual.csv", index=False)
    budget.to_csv(args.output / "diffusion.csv")


if __name__ == "__main__":
    main()

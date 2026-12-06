"""Verify the regional rollout allowance through the ordinary ZEN-garden CLI."""

import argparse
import json
import math
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from build_and_run import HOURS, HYDROGEN_MW, TECHNOLOGY, Case, build, solve

ROLLOUT_VARIANT = "bcr_erw_oae_electrochemical_rollout"
CONTROL_VARIANT = "bcr_erw_oae_electrochemical"
SETTING = "regional_rollout_tco2_per_year"
PLANT_TPH = 100_000 * 1.5 / (HOURS * 0.90)


@dataclass
class RolloutCase:
    """Synthetic hydrogen demand in multiples of commercial plant output."""

    name: str
    demand: dict[str, float]
    years: tuple[int, ...] = (2026, 2030)
    override: float | None = None
    rollout: bool = True
    delay: bool = False


def cases():
    """Provide demand above each relevant diffusion bound."""
    both_coasts = {"DE": 1.5, "FR": 1.5}
    return (
        RolloutCase("single_coast", {"DE": 4, "FR": 0}),
        RolloutCase("shared_coasts", both_coasts),
        RolloutCase("shared_with_inland", both_coasts | {"CH": 4}),
        RolloutCase("split_allowance", {"DE": 0.75, "FR": 0.75}),
        RolloutCase("partial_allowance", {"DE": 0.25, "FR": 0.25}),
        RolloutCase(
            "late_first_build", {"DE": 4, "FR": 0}, (2026, 2030, 2034), delay=True
        ),
        RolloutCase("growth", {"DE": 4, "FR": 0}, (2026, 2030, 2034)),
        RolloutCase("half_allowance", {"DE": 4, "FR": 0}, override=50_000),
        RolloutCase("unconstrained", {"DE": 4, "FR": 0}, rollout=False),
    )


def build_case(case: RolloutCase, work: Path) -> Path:
    """Use production rollout inputs with synthetic demand, import and geography."""
    import pandas as pd
    from zen_creator.utils.settings import ModelSet

    from zen_europe.elements.conversion_technologies.electrolysis import Electrolysis
    from zen_europe.model_creator import DATA_PATH

    nodes = list(case.demand)
    models = ModelSet.load_from_yaml(DATA_PATH / "models.yaml")
    name = ROLLOUT_VARIANT if case.rollout else CONTROL_VARIANT
    settings = {
        "investment": {"use_diffusion_rates": True, "use_existing_capacities": False},
        "electrochemical_oae": models.settings_patch(name).get(
            "electrochemical_oae", {}
        ),
    }
    if case.override is not None:
        settings["electrochemical_oae"][SETTING] = case.override
    if case.delay:
        # Conventional electrolysis also produces recoverable heat in v2.12.1.
        settings["structure"] = {
            "set_carriers": ["hydrogen", "olivine", "recoverable_waste_heat"]
        }

    def configure(model, source):
        hydrogen = model.elements["hydrogen"]
        hydrogen.demand.set_data(
            df=pd.Series(
                {
                    node: value * PLANT_TPH * 0.90 * HYDROGEN_MW
                    for node, value in case.demand.items()
                },
                name="demand",
            ).rename_axis("node"),
            yearly_variations_df=pd.Series(
                1.0,
                index=pd.Index(model.settings.time.years, name="year"),
                name="demand",
            ),
            unit="MW",
            source=source,
        )
        hydrogen.availability_import.set_data(default_value=math.inf, source=source)
        hydrogen.availability_import_yearly.set_data(
            default_value=math.inf, source=source
        )
        hydrogen.price_import.set_data(
            default_value=100_000, unit="Euro/MWh", source=source
        )
        model.energy_system.set_edges.set_data(
            df=pd.DataFrame(
                {"node_from": ["DE", "FR"], "node_to": ["FR", "DE"]},
                index=pd.Index(["DE-FR", "FR-DE"], name="edge"),
            ),
            source=source,
        )
        if case.delay:
            # Prevent anticipation in 2030 while retaining other years' limits.
            plant = model.elements[TECHNOLOGY]
            limit = plant.capacity_limit.df.copy()
            limit.loc[(slice(None), 2030)] = 0
            plant.capacity_limit.set_data(df=limit, source=source)

            # Use a fixed installed donor. Its growth rate is irrelevant and its
            # European offshore-wind calibration cannot be fitted in this fixture.
            electrolysis = Electrolysis(model)
            model.elements[electrolysis.name] = electrolysis
            with patch.object(model.settings.investment, "use_diffusion_rates", False):
                electrolysis.build()
            electrolysis.capacity_limit.set_data(
                default_value=0,
                df=pd.Series({"DE": 1.0}, name="capacity_limit").rename_axis("node"),
                unit="MW",
                source=source,
            )
            electrolysis.capacity_existing.set_data(
                df=pd.Series({("DE", 2025): 1.0}, name="capacity_existing").rename_axis(
                    ["node", "year_construction"]
                ),
                unit="MW",
                source=source,
            )

    return build(
        Case(case.name, case.years),
        work,
        nodes=nodes,
        settings_patch=settings,
        configure=configure,
    )


def check(case: RolloutCase, result: Path) -> None:
    """Assert the model-unit allowance and yearly additions in physical units."""
    import numpy as np
    import pandas as pd
    import pint
    import xarray as xr

    units = pint.UnitRegistry()
    units.load_definitions(str(result / "unit_definitions.txt"))
    nodes = list(case.demand)
    selection = {"set_technologies": TECHNOLOGY, "set_capacity_types": "power"}
    with (
        xr.open_dataset(result / "variables.nc") as variables,
        xr.open_dataset(result / "parameters.nc") as params,
        pd.HDFStore(result / "variables_units.h5", mode="r") as variable_units,
        pd.HDFStore(result / "parameters_units.h5", mode="r") as parameter_units,
    ):
        additions = variables.capacity_addition.sel(**selection, set_location=nodes)
        capacity_unit = variable_units["capacity_addition"].loc[(TECHNOLOGY, "power")]
        additions = (
            additions.fillna(0) * units.Quantity(1, capacity_unit).to("tproduct/h").m
        )
        regional = additions.sum("set_location").values

        rate = 0.13 if case.rollout else math.inf
        np.testing.assert_allclose(
            params.max_diffusion_rate.sel(set_technologies=TECHNOLOGY), rate
        )
        assert np.isposinf(params.knowledge_spillover_rate.item())
        np.testing.assert_allclose(
            params.capacity_existing.sel(**selection).fillna(0), 0
        )
        np.testing.assert_allclose(
            params.capacity_investment_existing.sel(**selection).fillna(0), 0
        )
        np.testing.assert_allclose(additions.sel(set_years=0), 0)
        if "CH" in nodes:
            np.testing.assert_allclose(additions.sel(set_location="CH"), 0)

        allowance = PLANT_TPH * (
            case.override / 100_000 if case.override is not None else 1
        )
        per_node = params.capacity_addition_unbounded.sel(
            set_technologies=TECHNOLOGY
        ).item()
        unit = parameter_units["capacity_addition_unbounded"].loc[TECHNOLOGY]
        per_node = units.Quantity(per_node, unit).to("tproduct/h").m
        np.testing.assert_allclose(
            per_node, allowance / len(nodes) if case.rollout else 0
        )

        if case.delay:
            assert params.market_share_unbounded.item() > 0
            np.testing.assert_allclose(
                variables.capacity_addition.sel(
                    set_technologies="electrolysis",
                    set_capacity_types="power",
                    set_location=nodes,
                ).fillna(0),
                0,
                atol=1e-10,
            )
            previous = variables.capacity_previous.sel(
                set_technologies="electrolysis",
                set_capacity_types="power",
                set_location="DE",
                set_years=2,
            )
            assert previous.item() > 0
            expected = [0, 0, allowance]
        elif len(case.years) == 3:
            # ZEN-garden uses an undepreciated immediately previous addition.
            growth_rate = (1 + rate) ** (case.years[2] - case.years[1]) - 1
            expected = [0, allowance, allowance + growth_rate * regional[1]]
        else:
            demand_capacity = PLANT_TPH * sum(
                value for node, value in case.demand.items() if node != "CH"
            )
            expected = [
                0,
                min(allowance, demand_capacity) if case.rollout else demand_capacity,
            ]

        np.testing.assert_allclose(regional, expected, atol=1e-7)
        if case.demand["FR"] == 0:
            np.testing.assert_allclose(additions.sel(set_location="FR"), 0, atol=1e-7)
        elif case.name in {"split_allowance", "partial_allowance"}:
            assert (additions.sel(set_location=["DE", "FR"], set_years=1) > 0).all()
        print(
            json.dumps(
                {
                    "case": case.name,
                    "yearly_additions_tph": dict(
                        zip(case.years, regional.tolist(), strict=True)
                    ),
                }
            )
        )


def main():
    """Generate fixtures, solve each one, and check their saved outputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--solver-cli", type=Path, default=shutil.which("zen-garden"))
    parser.add_argument("--check", choices=[case.name for case in cases()])
    args = parser.parse_args()
    if args.check:
        check(next(case for case in cases() if case.name == args.check), args.output)
        return
    if args.solver_cli is None:
        parser.error("Install zen-garden or provide --solver-cli.")
    for case in cases():
        work = args.output.resolve() / case.name
        dataset = build_case(case, work)
        result = solve(dataset, work, args.solver_cli)
        subprocess.run(
            [
                str(args.solver_cli.parent / "python"),
                __file__,
                str(result),
                "--check",
                case.name,
            ],
            check=True,
        )


if __name__ == "__main__":
    main()

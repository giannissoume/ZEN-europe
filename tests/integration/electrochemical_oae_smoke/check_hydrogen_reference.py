"""Check matched normalization and native hydrogen diffusion using the CLI."""

import argparse
import json
import math
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

from build_and_run import HYDROGEN_MW, TECHNOLOGY, Case, build, solve

LEGACY_DATA = DATA_PATH.parent / "tests" / "fixtures" / "legacy"

CONTROL = "bcr_erw_oae_electrochemical_rollout_2034"
ALTERNATIVE = f"{CONTROL}_hydrogen_reference"
YEARS = (2030, 2034, 2038, 2042)
CASES = ("equivalent", "unseeded", "donors", "feedback_control", "feedback_hydrogen")


def build_case(name, work):
    """Use the actual plant with controlled hydrogen supply and demand."""
    import pandas as pd
    from zen_creator.elements.conversion_technologies.conversion_technology import (
        GenericConversionTechnology,
    )
    from zen_creator.utils.settings import ModelSet

    from zen_europe.model_creator import DATA_PATH

    models = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    variant = CONTROL if name.endswith("control") else ALTERNATIVE
    settings = {
        "electrochemical_oae": models.settings_patch(variant)["electrochemical_oae"],
        "investment": {"use_diffusion_rates": True, "use_existing_capacities": False},
    }

    def configure(model, source):
        nodes = model.config.system.set_nodes
        hydrogen = model.elements["hydrogen"]
        hydrogen.demand.set_data(default_value=50, df=None, unit="MW", source=source)
        hydrogen.demand.set_data(
            yearly_variations_df=pd.Series(
                1.0, index=pd.Index(YEARS, name="year"), name="demand"
            ),
            source=source,
        )
        hydrogen.availability_import.set_data(default_value=math.inf, source=source)
        hydrogen.availability_import_yearly.set_data(
            default_value=math.inf, source=source
        )
        hydrogen.price_import.set_data(
            default_value=100_000, unit="Euro/MWh", source=source
        )

        def donor(tech, seed, *, reference="hydrogen", expand=False):
            element = GenericConversionTechnology(tech, model)
            model.elements[tech] = element

            def set_attribute(name, value, unit=None):
                element.attributes[name].set_data(
                    default_value=value, unit=unit, source=source
                )

            set_attribute("lifetime", 40)
            set_attribute("reference_carrier", [reference])
            set_attribute("input_carrier", ["electricity"])
            set_attribute("output_carrier", ["hydrogen"])
            dependent = "electricity" if reference == "hydrogen" else "hydrogen"
            set_attribute(
                "conversion_factor",
                [{dependent: {"default_value": 1, "unit": "MWh/MWh"}}],
            )
            set_attribute("max_diffusion_rate", 0, "1")
            set_attribute("max_load", int(expand), "1")
            if not expand:
                element.capacity_limit.set_data(
                    df=pd.Series(
                        {
                            (node, year): seed if node == "DE" else 0
                            for node in nodes
                            for year in YEARS
                        },
                        name="capacity_limit",
                    ).rename_axis(["node", "year"]),
                    unit="MW",
                    source=source,
                )
            if seed:
                element.capacity_existing.set_data(
                    df=pd.Series(
                        {("DE", 2029): seed}, name="capacity_existing"
                    ).rename_axis(["node", "year_construction"]),
                    unit="MW",
                    source=source,
                )
            element.build()

        # This electricity-referenced conversion also outputs hydrogen.
        donor("electricity_reference", 900, reference="electricity")
        if name == "donors":
            donor("SMR", 100)
            donor("electrolysis", 50)
            donor("other_hydrogen_conversion", 25)
        elif name.startswith("feedback"):
            donor("SMR", 100)
            donor("electrolysis", 0, expand=True)
            # Match the installed sea plant at 2 MW in 2034 so the subsequent
            # difference in electrolysis's ceiling isolates peer feedback.
            plant = model.elements[TECHNOLOGY]
            capacity = 2 if variant == ALTERNATIVE else 2 / HYDROGEN_MW
            limit = plant.capacity_limit.df.sort_index()
            limit.loc[("DE", slice(2034, None))] = capacity
            plant.capacity_limit.set_data(df=limit, source=source)

    return build(
        Case(name, YEARS),
        work,
        nodes=("DE", "CH"),
        settings_patch=settings,
        configure=configure,
    )


def check(name, result):
    """Check the saved regional constraint against binding additions."""
    import numpy as np
    import pandas as pd
    import pint
    import xarray as xr
    from extract_electrochemical_oae_rollout import (
        PLANT_CAPACITY,
        diffusion,
        extract,
    )

    annual, _ = extract(result)
    assert (annual.loc[annual.node == "CH", "new_capacity_plants"].abs() < 1e-8).all()
    assert (annual.loc[annual.year < 2034, "new_capacity_plants"].abs() < 1e-8).all()
    system = json.loads((result / "system.json").read_text())
    units = pint.UnitRegistry()
    units.load_definitions(str(result / "unit_definitions.txt"))
    close = np.testing.assert_allclose
    with (
        xr.open_dataset(result / "variables.nc") as variables,
        xr.open_dataset(result / "parameters.nc") as params,
        pd.HDFStore(result / "variables_units.h5", mode="r") as saved_units,
        pd.HDFStore(result / "sets.h5", mode="r") as sets,
    ):
        references = sets["set_reference_carriers"]
        close(params.market_share_unbounded.item(), 0.02)
        assert np.isposinf(params.knowledge_spillover_rate.item())
        close(params.max_diffusion_rate.sel(set_technologies=TECHNOLOGY), 0.13)
        close(params.capacity_existing.sel(set_technologies=TECHNOLOGY).fillna(0), 0)

        def budget(tech):
            unit = saved_units["capacity_addition"].loc[(tech, "power")]
            target = "MW" if references[tech] == "hydrogen" else "tproduct/h"
            scale = units.Quantity(1, unit).to(target).m
            return diffusion(variables, params, system, references, tech) * scale

        sea = budget(TECHNOLOGY)
        if name != "feedback_control":
            close(sea["explicit_allowance"], 0)
        else:
            close(sea["explicit_allowance"], PLANT_CAPACITY["olivine"][0])
        close(sea["existing_knowledge"], 0)
        report = {"case": name, "seawater": sea.round(8).to_dict(orient="index")}
        if name == "unseeded":
            assert not sea.filter(like="donor_").columns.size
            close(sea["new_capacity"], 0, atol=1e-8)
        elif name == "donors":
            assert set(sea.filter(like="donor_")) == {
                "donor_SMR",
                "donor_electrolysis",
                "donor_other_hydrogen_conversion",
            }
            close(sea["donor_SMR"], 2)
            close(sea["donor_electrolysis"], 1)
            close(sea["donor_other_hydrogen_conversion"], 0.5)
            growth = 1.13**4 - 1
            close(sea.at[2038, "earlier_builds"], growth * 3.5)
            close(
                sea.at[2042, "earlier_builds"],
                growth * (0.9**4 * 3.5 + sea.at[2038, "new_capacity"]),
            )
            close(sea.loc[2034:, "headroom"], 0, atol=1e-8)
            close(sea.at[2034, "new_capacity"], 3.5)
        else:
            electrolysis = budget("electrolysis")
            close(electrolysis["donor_SMR"], 2)
            close(electrolysis["headroom"], 0, atol=1e-8)
            if name == "feedback_hydrogen":
                close(sea.at[2034, "new_capacity"], 2)
                close(electrolysis["donor_seawater_mineralization"], [0, 0, 0.04, 0.04])
                close(electrolysis.at[2038, "new_capacity"], 2.04)
            else:
                close(sea.at[2034, "new_capacity"] * HYDROGEN_MW, 2)
                assert "donor_seawater_mineralization" not in electrolysis
                close(electrolysis.at[2038, "new_capacity"], 2)
            report["electrolysis_mw"] = electrolysis.round(8).to_dict(orient="index")
        print(json.dumps(report))


def check_equivalence(control, alternative):
    """Compare physical flows and total costs for identical activity."""
    import numpy as np
    import pandas as pd
    import xarray as xr
    from check_results import check as check_balances
    from extract_electrochemical_oae_rollout import extract

    case = Case("equivalent", (2034,), (2034,), (2034,))
    exchange_file = control.parent.parent.parent / "exchange.txt"
    exchange = float(exchange_file.read_text())
    olivine = check_balances(control, asdict(case), exchange)
    hydrogen = check_balances(
        alternative, asdict(case) | {"reference_carrier": "hydrogen"}, exchange
    )
    pd.testing.assert_frame_equal(
        pd.DataFrame(olivine), pd.DataFrame(hydrogen), rtol=1e-8, atol=1e-8
    )
    for result in (control, alternative):
        with xr.open_dataset(result / "parameters.nc") as params:
            rate = params.max_diffusion_rate.sel(set_technologies=TECHNOLOGY)
            assert np.isposinf(rate).all()
        annual, budget = extract(result)
        assert budget.loc[2034, "new_capacity_plants"] > 0
        np.testing.assert_allclose(
            budget["new_capacity_plants"],
            annual.groupby("year")["new_capacity_plants"].sum(),
        )
        assert budget[["ceiling_plants", "headroom_plants"]].isna().all().all()
    print(json.dumps({"case": "equivalent", "matched_totals": hydrogen}))


def main():
    """Run the fixtures, using the solver environment to read its output."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--solver-cli", type=Path, default=shutil.which("zen-garden"))
    parser.add_argument("--check", choices=CASES)
    parser.add_argument("--alternative", type=Path)
    args = parser.parse_args()
    if args.check == "equivalent":
        check_equivalence(args.output, args.alternative)
        return
    if args.check:
        check(args.check, args.output)
        return
    if args.solver_cli is None:
        parser.error("Install zen-garden or provide --solver-cli.")

    from zen_creator.utils.settings import ModelSet

    from zen_europe.datasets.datasets.financial.ECB import ECBDollar2Euro
    from zen_europe.model_creator import DATA_PATH

    output = args.output.resolve()
    checker = [str(args.solver_cli.parent / "python"), __file__]
    models = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    exchange = ECBDollar2Euro(DATA_PATH / "raw_data").get_dollar2euro(2025)
    equivalence = output / "equivalent"
    equivalence.mkdir(parents=True, exist_ok=True)
    (equivalence / "exchange.txt").write_text(str(exchange))
    results = []
    for variant, reference in ((CONTROL, "olivine"), (ALTERNATIVE, "hydrogen")):
        work = equivalence / reference
        case = Case(reference, (2034,), (2034,), (2034,))
        dataset = build(
            case,
            work,
            settings_patch={
                "electrochemical_oae": models.settings_patch(variant)[
                    "electrochemical_oae"
                ]
            },
        )
        results.append(solve(dataset, work, args.solver_cli))
    subprocess.run(
        checker
        + [str(results[0]), "--check", "equivalent", "--alternative", str(results[1])],
        check=True,
    )

    for name in CASES[1:]:
        work = output / name
        dataset = build_case(name, work)
        result = solve(dataset, work, args.solver_cli)
        subprocess.run(checker + [str(result), "--check", name], check=True)


if __name__ == "__main__":
    main()

"""Solve liming and ERW timing cases using the ordinary ZEN-garden CLI."""

import argparse
import csv
import json
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

LEGACY_DATA = DATA_PATH.parent / "tests" / "fixtures" / "legacy"

HOURS = 8760
TONNES = 1000
NODES = ("DE", "FR")
APP = "lime_ocean_application"
KILN = "lime_production_ccs"
ERW = "basalt_application"
MARINE_HYDRATE = "hydrated_lime_for_application"
LIMING_OUTPUT = "liming_oae_uptake_annual"
ERW_OUTPUT = "basalt_removal_annual"
GROSS = 0.8908906882591094
COBO_POTENTIAL = 0.25138763078235477
ERW_IMMEDIATE = COBO_POTENTIAL
COBO_FRACTION = 0.05690366736301161
FIRST_YEARS = tuple(range(2026, 2030))


@dataclass
class Case:
    """Annual physical schedules, accounting options, and investment grid."""

    name: str
    interval: int = 4
    liming_delay: bool = True
    erw_delay: bool = False
    lime_years: tuple[int, ...] = FIRST_YEARS
    legacy_carrier: bool = False


CASES = (
    Case("immediate", liming_delay=False),
    Case("liming_four"),
    Case("liming_two", interval=2),
    Case("erw_only", liming_delay=False, erw_delay=True),
    Case("both_four", erw_delay=True),
    Case("both_two", interval=2, erw_delay=True),
    Case("liming_zero", lime_years=()),
    Case("liming_final_year", lime_years=(2050,)),
    Case("historical_hydrate", legacy_carrier=True),
)


def build_case(case, fixture):
    """Force known schedules through actual pathway elements and a storage sink."""
    import pandas as pd
    from zen_creator.utils.settings import ModelSet

    from zen_europe.model_creator import DATA_PATH

    models = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    settings = models.settings_patch("bcr_erw_oae_liming_delayed")
    settings = {
        "basalt_erw": {"use_delayed_removal": case.erw_delay},
        "liming_oae": settings["liming_oae"] if case.liming_delay else {},
        "structure": {
            "set_carriers": [
                "limestone",
                "hydrated_lime",
                MARINE_HYDRATE,
                "carbon",
                "basalt",
                "ground_basalt",
            ],
            "set_conversion_technologies": [
                KILN,
                "lime_to_application",
                APP,
                "basalt_grinding",
                ERW,
            ],
        },
    }

    def configure(model, source, coeff):
        # Separate unequal time-step durations without changing annual demand.
        price = pd.Series(
            [50_000] * 2900 + [75_000] * (HOURS - 2900),
            index=pd.Index(range(HOURS), name="time"),
            name="price_import",
        )
        model.elements["electricity"].price_import.set_data(df=price, source=source)
        for tech, active_years in ((APP, case.lime_years), (ERW, FIRST_YEARS)):
            element = model.elements[tech]
            element.capacity_lower_limit.set_data(
                default_value=TONNES / len(NODES) / HOURS,
                unit="tproduct/h",
                source=source,
            )
            element.min_full_load_hours_fraction.set_data(
                df=pd.Series(
                    {
                        year: float(year in active_years)
                        for year in model.settings.time.years
                    },
                    name="min_full_load_hours_fraction",
                ).rename_axis("year"),
                source=source,
            )

        if case.legacy_carrier:
            # Form the graph shipped with the archived Euler job.
            app = model.elements[APP]
            app.reference_carrier.set_data(
                default_value=["hydrated_lime"], source=source
            )
            app.input_carrier.set_data(
                default_value=["hydrated_lime", "truck_mileage", "diesel"],
                source=source,
            )
            del model.elements["lime_to_application"]
            del model.elements[MARINE_HYDRATE]
        if case.liming_delay and case.erw_delay and case.interval == 2:
            model.config.plugins = dict(reversed(model.config.plugins.items()))

        def factor(tech, carrier):
            factors = model.elements[tech].conversion_factor.default_value
            return next(
                row[carrier]["default_value"] for row in factors if carrier in row
            )

        coeff["erw_power"] = factor("basalt_grinding", "electricity")
        coeff["erw_diesel"] = factor(ERW, "diesel")
        coeff["erw_delivery"] = factor(ERW, "truck_mileage")

    return fixture.build(
        case.name,
        force=False,
        nodes=NODES,
        years=tuple(range(2026, 2051, case.interval)),
        operating_steps=2,
        settings_patch=settings,
        configure=configure,
    )


def check(payload):
    """Reconstruct annual mass, capture, uptake and both emissions balances."""
    import numpy as np
    import pandas as pd
    import pint
    import xarray as xr

    case_data = payload["case"]
    case = Case(**(case_data | {"lime_years": tuple(case_data["lime_years"])}))
    result = Path(payload["result"])
    coeff = payload["coefficients"]
    years = list(range(2026, 2051, case.interval))
    blocks = [range(year, min(year + case.interval, 2051)) for year in years]
    widths = np.array([len(block) for block in blocks])
    assert widths[-1] == 1
    time_steps = json.loads((result / "dict_all_sequence_time_steps.json").read_text())[
        "time_steps_year2operation"
    ]
    registry = pint.UnitRegistry()
    registry.load_definitions(str(result / "unit_definitions.txt"))

    def close(actual, expected):
        np.testing.assert_allclose(actual, expected, rtol=1e-7, atol=1e-6)

    with (
        xr.open_dataset(result / "variables.nc") as values,
        xr.open_dataset(result / "parameters.nc") as params,
        pd.HDFStore(result / "variables_units.h5", mode="r") as units,
    ):

        def annual(array, location):
            totals = []
            for i in range(len(years)):
                selection = {"set_time_steps_operation": time_steps[str(i)]}
                duration = params.time_steps_operation_duration.sel(**selection)
                assert sorted(duration.values) == [2900, HOURS - 2900]
                totals.append(
                    (array.sel(**selection) * duration)
                    .sum(["set_time_steps_operation", location])
                    .item()
                )
            return np.array(totals)

        def flow(direction, tech, carrier, target):
            variable = f"flow_conversion_{direction}"
            selection = {
                "set_conversion_technologies": tech,
                f"set_{direction}_carriers": carrier,
            }
            scale = (
                registry.Quantity(1, units[variable].loc[(tech, carrier)]).to(target).m
            )
            return annual(values[variable].sel(**selection), "set_nodes") * scale

        emission_unit = units["carbon_emissions_annual"].iloc[0]
        assert emission_unit == "megaton"
        tco2 = registry.Quantity(1, emission_unit).to("metric_ton").m
        lime = np.array([TONNES if year in case.lime_years else 0 for year in years])
        basalt = np.array([TONNES if year in FIRST_YEARS else 0 for year in years])
        hydrate = "hydrated_lime" if case.legacy_carrier else MARINE_HYDRATE
        close(flow("input", APP, hydrate, "tproduct/h"), lime)
        close(flow("output", KILN, "hydrated_lime", "tproduct/h"), lime)
        close(flow("input", ERW, "ground_basalt", "tproduct/h"), basalt)
        capture = flow("output", KILN, "carbon", "tCO2/h")
        close(capture, lime * coeff["carbon"])
        close(flow("input", "fixture_storage", "carbon", "tCO2/h"), capture)
        close(flow("input", KILN, "natural_gas", "GWh/h"), lime * coeff["natural_gas"])

        for tech, expected in (
            (KILN, lime * coeff["process"]),
            ("fixture_storage", -capture),
            (APP, 0 if case.liming_delay else -lime * GROSS),
            (ERW, 0 if case.erw_delay else -basalt * ERW_IMMEDIATE),
        ):
            rate = values.carbon_emissions_technology.sel(set_technologies=tech)
            close(annual(rate, "set_location") * tco2, expected)

        def cohort_uptake(applied_years, annual_weights):
            return np.array(
                [
                    TONNES
                    * sum(
                        annual_weights[year - source]
                        for year in block
                        for source in applied_years
                        if 0 <= year - source < len(annual_weights)
                    )
                    / len(block)
                    for block in blocks
                ]
            )

        def saved_uptake(name, active, expected):
            assert (name in values) == active
            if not active:
                return expected
            assert values[name].dims == ("set_years",)
            assert units[name].iloc[0] == emission_unit
            absolute = values[name].values * tco2
            close(absolute, expected)
            return absolute

        liming_expected = cohort_uptake(
            case.lime_years, np.array(payload["shares"]) * GROSS
        )
        weathering_kernel = np.r_[
            0, COBO_POTENTIAL * COBO_FRACTION * (1 - COBO_FRACTION) ** np.arange(25)
        ]
        erw_expected = cohort_uptake(FIRST_YEARS, weathering_kernel)
        liming = saved_uptake(
            LIMING_OUTPUT,
            case.liming_delay,
            liming_expected if case.liming_delay else lime * GROSS,
        )
        erw = saved_uptake(
            ERW_OUTPUT,
            case.erw_delay,
            erw_expected if case.erw_delay else basalt * ERW_IMMEDIATE,
        )
        if case.lime_years == FIRST_YEARS and case.liming_delay:
            assert (liming[lime == 0] > 0).any()
            close(liming @ widths, 4 * TONNES * GROSS)
        elif case.lime_years == (2050,):
            close(liming[:-1], 0)
            close(liming[-1] / TONNES, 0.4300084563507669)
        elif not case.lime_years:
            close(liming, 0)

        carrier = values.carbon_emissions_carrier_total.values * tco2
        baseline = len(NODES) * 0.001 * 0.1 * HOURS
        per_lime = (
            1000
            * (
                coeff["electricity"] * 0.1
                + coeff["natural_gas"] * coeff["gas_ci"]
                + coeff["diesel"] * 0.267
            )
            + 100 * 0.0001
        )
        per_basalt = 1000 * (coeff["erw_power"] * 0.1 + coeff["erw_diesel"] * 0.267) + (
            coeff["erw_delivery"] * 0.0001
        )
        close(carrier, baseline + lime * per_lime + basalt * per_basalt)
        technology = lime * coeff["process"] - capture - liming - erw
        close(values.carbon_emissions_technology_total * tco2, technology)
        annual_net = carrier + technology
        close(values.carbon_emissions_annual * tco2, annual_net)
        close(
            values.carbon_emissions_cumulative * tco2,
            np.r_[0, np.cumsum((annual_net * widths)[:-1])] + annual_net,
        )
        print(
            json.dumps(
                {
                    "case": case.name,
                    "liming_credited_tco2": float(liming @ widths),
                    "erw_credited_tco2": float(erw @ widths),
                    "kiln_capture_tco2_in_first_period": float(capture[0]),
                    "first_period_carrier_emissions_tco2": float(carrier[0]),
                    "first_period_net_tco2": float(annual_net[0]),
                }
            ),
            flush=True,
        )


def main():
    """Generate, solve, and verify the tied application schedules."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--solver-cli", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        check(json.loads(args.output.read_text()))
        return

    import build_and_run as fixture

    from zen_europe.model_creator import DATA_PATH

    source = DATA_PATH / "raw_data/03-technology/oae_liming/cworthy_liming_timing.csv"
    with source.open() as stream:
        shares = [float(row["share"]) for row in csv.DictReader(stream)]
    solver = args.solver_cli or fixture.ROOT.parent / ".conda/zen-solve/bin/zen-garden"
    fixture.OUTPUT = args.output.resolve()
    for case in CASES:
        dataset, coefficients = build_case(case, fixture)
        saved = fixture.solve_dataset(dataset, executable=solver)
        payload = fixture.OUTPUT / (case.name + "-check.json")
        payload.write_text(
            json.dumps(
                {
                    "case": asdict(case),
                    "result": str(saved),
                    "coefficients": coefficients,
                    "shares": shares,
                }
            )
        )
        subprocess.run(
            [str(solver.parent / "python"), __file__, str(payload), "--check"],
            check=True,
        )


if __name__ == "__main__":
    main()

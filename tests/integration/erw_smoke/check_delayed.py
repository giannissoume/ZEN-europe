"""Verify delayed accounting with the actual ERW pathway and ZEN-garden CLI."""

import argparse
import json
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

LEGACY_DATA = DATA_PATH.parent / "tests" / "fixtures" / "legacy"

PARENT = "bcr_erw_oae_electrochemical_rollout_2034"
DELAYED = PARENT + "_erw_delayed"
PLUGIN = "zen_europe_erw_timing"
APP = "basalt_application"
GROUND = "ground_basalt"
PROCESS = "fixture_process"
NODES = ("CH", "DE")
SHARE = (0.6, 0.4)
HOURS = 8760
BASE_POWER = 1e-8  # GW per node, each for demand and the fixture process
PROCESS_CI = 180.0  # tCO2/GWh
POTENTIAL = 1 / 3.9779204604771325
FRACTION = 3.9779204604771325 / 69.9062230049315


@dataclass
class Case:
    """One physical application schedule and its grid."""

    name: str
    interval: int = 4
    active_years: tuple[int, ...] = tuple(range(2026, 2030))
    delayed: bool = True
    capped: bool = False


CASES = (
    Case("immediate", delayed=False),
    Case("zero", active_years=()),
    Case("first_four_year"),
    Case("first_two_year", interval=2),
    Case("last_only", active_years=(2050,)),
    Case("last_only_capped", active_years=(2050,), capped=True),
)


def build(case, fixture):
    """Use two real grinding and application sites with synthetic service imports."""
    import pandas as pd
    from zen_creator.elements.conversion_technologies.conversion_technology import (
        GenericConversionTechnology,
    )
    from zen_creator.utils.settings import ModelSet

    from zen_europe.model_creator import DATA_PATH

    name = DELAYED if case.delayed else PARENT
    models = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")

    def configure(model, source):
        # The physical one-tonne schedule is a small flow in ktproduct/hour.
        model.config.solver.solver_options.update(
            FeasibilityTol=1e-9, OptimalityTol=1e-9, Threads=2
        )
        electricity = model.elements["electricity"]
        electricity.demand.set_data(default_value=BASE_POWER, source=source)
        price = pd.Series(
            [50_000] * 2400 + [75_000] * 3000 + [100_000] * 3360,
            index=pd.Index(range(HOURS), name="time"),
            name="price_import",
        )
        electricity.price_import.set_data(df=price, source=source)

        # Capacity can exist in every year. A synthetic utilization requirement
        # forces the prescribed application only in the selected years.
        app = model.elements[APP]
        app.capacity_lower_limit.set_data(
            df=pd.Series(
                {
                    node: 2 * share / HOURS
                    for node, share in zip(NODES, SHARE, strict=True)
                },
                name="capacity_lower_limit",
            ).rename_axis("node"),
            unit="tproduct/h",
            source=source,
        )
        app.min_full_load_hours_fraction.set_data(
            df=pd.Series(
                {
                    year: 0.5 if year in case.active_years else 0
                    for year in model.settings.time.years
                },
                name="min_full_load_hours_fraction",
            ).rename_axis("year"),
            source=source,
        )

        # Keep a separate nonzero technology emission term in the balance.
        process = GenericConversionTechnology(PROCESS, model, power_unit="GW")
        process.reference_carrier.set_data(default_value=["electricity"], source=source)
        process.input_carrier.set_data(default_value=["electricity"], source=source)
        process.capacity_lower_limit.set_data(default_value=BASE_POWER, source=source)
        process.min_full_load_hours_fraction.set_data(default_value=1, source=source)
        process.lifetime.set_data(default_value=100, source=source)
        process.carbon_intensity_technology.set_data(
            default_value=PROCESS_CI, unit="ton/GWh", source=source
        )
        model.elements[PROCESS] = process
        if case.name == "zero":
            # Exercise quarry imports and grinding with no actual field spreading.
            model.elements[GROUND].demand.set_data(
                default_value=0.5 / HOURS, unit="tproduct/h", source=source
            )
        if case.capped:
            # Avoid the Gurobi IIS re-read rounding the small emissions bound.
            model.config.solver.name = "highs"
            model.config.solver.solver_options = {
                "primal_feasibility_tolerance": 1e-9,
                "dual_feasibility_tolerance": 1e-9,
                "threads": 2,
            }
            # The last cohort's tail would more than cover this negative limit.
            # Its annual emissions in 2050 must instead make the case infeasible.
            model.elements["basalt"].availability_import_yearly.set_data(
                default_value=0,
                df=pd.Series(
                    {2050: 1.0}, name="availability_import_yearly"
                ).rename_axis("year"),
                unit="tproduct",
                source=source,
            )
            model.energy_system.carbon_emissions_annual_limit.set_data(
                df=pd.Series(
                    {2050: -0.01}, name="carbon_emissions_annual_limit"
                ).rename_axis("year"),
                unit="ton",
                source=source,
            )

    return fixture.build_dataset(
        case.name,
        force=False,
        nodes=NODES,
        last_year=2050,
        interval=case.interval,
        operating_steps=3,
        basalt_erw=models.settings_patch(name).get("basalt_erw"),
        configure=configure,
    )


def calendar_reference(application):
    """Step the remaining mass annually, independently of the solver matrix."""
    stock = 0.0
    credits = {}
    for year, spread in application.items():
        reacted = stock * FRACTION
        credits[year] = reacted * POTENTIAL
        stock += spread - reacted
    return credits, stock * POTENTIAL


def check(payload):
    """Read saved units, periods, flows and emissions and assert the balances."""
    import numpy as np
    import pandas as pd
    import pint
    import xarray as xr

    case = Case(**payload["case"])
    coefficients = payload["coefficients"]
    result = Path(payload["result"])
    years = list(range(2026, 2051, case.interval))
    blocks = [range(y, min(y + case.interval, 2051)) for y in years]
    weights = np.array([len(block) for block in blocks])
    steps = json.loads((result / "dict_all_sequence_time_steps.json").read_text())[
        "time_steps_year2operation"
    ]

    def close(actual, expected, tol=2e-7):
        np.testing.assert_allclose(actual, expected, rtol=1e-7, atol=tol)

    units = pint.UnitRegistry()
    units.load_definitions(str(result / "unit_definitions.txt"))
    with (
        xr.open_dataset(result / "variables.nc") as ds,
        xr.open_dataset(result / "parameters.nc") as params,
        pd.HDFStore(result / "variables_units.h5", mode="r") as saved_units,
    ):

        def integrate(value):
            result_by_year = []
            for i, year in enumerate(years):
                ops = steps[str(i)]
                assert len(ops) == 3, (year, ops)
                hours = params.time_steps_operation_duration.sel(
                    set_time_steps_operation=ops
                )
                close(hours.sum(), HOURS)
                integral = (value.sel(set_time_steps_operation=ops) * hours).sum(
                    "set_time_steps_operation"
                )
                result_by_year.append(integral)
            return np.stack(result_by_year, axis=-1)

        mass_unit = saved_units["flow_conversion_input"].loc[(APP, GROUND)]
        assert "kilotproduct" in str(mass_unit)
        mass_scale = units.Quantity(1, mass_unit).to("tproduct/hour").magnitude
        flow = ds.flow_conversion_input.sel(
            set_conversion_technologies=APP,
            set_input_carriers=GROUND,
            set_nodes=list(NODES),
        )
        applied = integrate(flow) * mass_scale
        expected_mass = np.array([float(y in case.active_years) for y in years])
        close(applied, np.outer(SHARE, expected_mass))
        if case.active_years:
            active = steps[str(years.index(case.active_years[0]))]
            assert (
                flow.sel(set_time_steps_operation=active).max(
                    "set_time_steps_operation"
                )
                > flow.sel(set_time_steps_operation=active).min(
                    "set_time_steps_operation"
                )
            ).any()
        close(
            integrate(
                ds.flow_conversion_output.sel(
                    set_conversion_technologies="basalt_grinding",
                    set_output_carriers=GROUND,
                    set_nodes=list(NODES),
                )
            )
            * mass_scale,
            applied + (0.5 if case.name == "zero" else 0),
        )

        installed_power = ds.capacity.sel(
            set_technologies=APP, set_capacity_types="power"
        )
        assert (installed_power > 0).all()
        expected_curve, tail = calendar_reference(
            {year: float(year in case.active_years) for year in range(2026, 2051)}
        )
        expected_uptake = np.array(
            [
                sum(expected_curve[year] for year in block) / len(block)
                for block in blocks
            ]
        )
        emission_unit = saved_units["carbon_emissions_annual"].iloc[0]
        assert str(emission_unit) == "megaton"
        tco2_scale = units.Quantity(1, emission_unit).to("metric_ton").magnitude
        assert ("basalt_removal_annual" in ds) == case.delayed
        if case.delayed:
            assert saved_units["basalt_removal_annual"].iloc[0] == emission_unit
            removal = ds.basalt_removal_annual.values * tco2_scale
            close(removal, expected_uptake)
        else:
            removal = np.zeros(len(years))
            tail = 0
        immediate_credit = 0.25138763078235477
        direct = 0 if case.delayed else -immediate_credit * expected_mass
        ops_co2 = ds.carbon_emissions_technology.sel(
            set_technologies=APP, set_location=list(NODES)
        )
        close(integrate(ops_co2).sum(axis=0) * tco2_scale, direct)
        app_intensity = params.carbon_intensity_technology.sel(set_technologies=APP)
        close(
            app_intensity / (1000 / tco2_scale),
            0 if case.delayed else -immediate_credit,
        )

        carrier = ds.carbon_emissions_carrier_total.values * tco2_scale
        per_tonne = (
            coefficients["electricity_gwh_per_t"] * 100
            + coefficients["diesel_gwh_per_t"] * 267
            + coefficients["delivery_tkm_per_t"] * 0.0001
        )
        grinding_only = (
            coefficients["electricity_gwh_per_t"] * 100 if case.name == "zero" else 0
        )
        close(
            carrier,
            len(NODES) * 2 * BASE_POWER * HOURS * 100
            + expected_mass * per_tonne
            + grinding_only,
        )
        tech_total = len(NODES) * BASE_POWER * HOURS * PROCESS_CI + direct - removal
        close(ds.carbon_emissions_technology_total * tco2_scale, tech_total)
        annual = carrier + tech_total
        close(ds.carbon_emissions_annual * tco2_scale, annual)
        close(
            ds.carbon_emissions_cumulative * tco2_scale,
            np.r_[0, np.cumsum((annual * weights)[:-1])] + annual,
        )
        total = float(removal @ weights)
        if case.name.startswith("first"):
            close(total, 0.7358719883886286)
            close(tail, 0.2696785347407905)
            assert removal[-1] > 0 and expected_mass[-1] == 0
        print(
            json.dumps(
                {
                    "case": case.name,
                    "first_in_horizon_block_tco2_per_year": float(removal[0]),
                    "horizon_removal_tco2": total,
                    "post_horizon_tco2": tail,
                    "annual_carrier_emissions_first_block_tco2": float(carrier[0]),
                }
            ),
            flush=True,
        )


def main():
    """Generate the fixtures, run the ordinary CLI and check saved outputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--solver-cli", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        check(json.loads(args.output.read_text()))
        return

    import build_and_run as fixture

    solver = args.solver_cli or fixture.ROOT.parent / ".conda/zen-solve/bin/zen-garden"
    fixture.OUTPUT = args.output.resolve()
    one_tonne, remainder = calendar_reference(
        {y: float(y == 2026) for y in range(2026, 3000)}
    )
    assert one_tonne[2026] == 0
    assert abs(one_tonne[2027] - 0.014305) < 5e-7
    assert abs(sum(one_tonne[y] for y in range(2027, 2031)) - 0.0525181549) < 1e-10
    assert remainder < 1e-10 and abs(sum(one_tonne.values()) - POTENTIAL) < 1e-10

    datasets = {}
    for case in CASES:
        dataset, coefficients = build(case, fixture)
        datasets[case.name] = dataset
        result = fixture.solve(dataset, infeasible=case.capped, executable=solver)
        if case.capped:
            print(f"{case.name}: infeasible", flush=True)
            continue
        payload = result / "check_delayed.json"
        payload.write_text(
            json.dumps(
                {
                    "case": asdict(case),
                    "result": str(result),
                    "coefficients": coefficients,
                }
            )
        )
        subprocess.run(
            [str(solver.parent / "python"), __file__, str(payload), "--check"],
            check=True,
        )

    immediate = datasets["immediate"]
    delayed = datasets["zero"]
    paired = delayed / "config.yaml"
    plain = immediate.parent / "config.yaml"
    for dataset, config, error in (
        (delayed, plain, "zen_europe_erw_plugin_required"),
        (immediate, paired, "requires its generated dataset with zero direct"),
    ):
        completed, _ = fixture.run_cli(dataset, config, executable=solver)
        assert completed.returncode != 0 and error in completed.stderr, completed.stderr
    print("Both unpaired config/dataset combinations rejected.", flush=True)

    import yaml

    rolling = shutil.copytree(
        delayed, delayed.with_name("rolling_horizon"), dirs_exist_ok=True
    )
    system_path = rolling / "system.yaml"
    system = yaml.safe_load(system_path.read_text())
    system["use_rolling_horizon"] = True
    system_path.write_text(yaml.safe_dump(system))
    completed, _ = fixture.run_cli(rolling, paired, executable=solver)
    assert completed.returncode != 0 and "requires the full horizon" in completed.stderr
    print("Rolling horizon rejected.", flush=True)

    unchecked = fixture.OUTPUT / "unchecked_units.yaml"
    config = yaml.safe_load(paired.read_text())
    config["solver"]["check_unit_consistency"] = False
    unchecked.write_text(yaml.safe_dump(config))
    completed, _ = fixture.run_cli(delayed, unchecked, executable=solver)
    assert completed.returncode != 0, completed.stdout
    assert "solver.check_unit_consistency: true" in completed.stderr, completed.stderr

    short_year = shutil.copytree(
        delayed, delayed.with_name("short_year"), dirs_exist_ok=True
    )
    system_path = short_year / "system.yaml"
    system = yaml.safe_load(system_path.read_text())
    system.update(total_hours_per_year=24, unaggregated_time_steps_per_year=24)
    system_path.write_text(yaml.safe_dump(system))
    completed, _ = fixture.run_cli(short_year, executable=solver)
    assert completed.returncode != 0, completed.stdout
    assert "8760 represented operating hours" in completed.stderr, completed.stderr
    print("Disabled unit checking and 24-hour years rejected.", flush=True)


if __name__ == "__main__":
    main()

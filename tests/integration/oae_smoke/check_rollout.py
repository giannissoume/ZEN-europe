"""Solve compact multi-country OAE rollout cases with the standard ZEN-garden CLI."""

import argparse
import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

LEGACY_DATA = DATA_PATH.parent / "tests" / "fixtures" / "legacy"

PARENT = "bcr_erw_oae_electrochemical_rollout"
COMPARISON = f"{PARENT}_2034"
KILN = "lime_production_ccs"
APP = "lime_ocean_application"
BRIDGE = "lime_to_application"
ELECTRO = "seawater_mineralization"
HYDRATE = "hydrated_lime"
MARINE_HYDRATE = "hydrated_lime_for_application"
STORAGE = "fixture_storage"
FOUR_YEAR_TPH = 2 * 300 / 24 * 1.94  # limestone input nameplate
ELECTRO_TPH = 100_000 * 1.5 / (8760 * 0.90)
SERVICE_TPH = 200
HOURS = 8760


@dataclass
class Case:
    """Model grid and synthetic conditions used to exercise each bound."""

    name: str
    years: tuple[int, ...]
    nodes: tuple[str, ...] = ("DE", "FR")
    sharing: bool = False
    delay: bool = False
    unused_service: bool = False
    same_reference: str | None = None
    parent: bool = False

    @property
    def interval(self) -> int:
        return self.years[1] - self.years[0]


CASES = (
    Case("first_2034", (2030, 2034)),
    Case("shared", (2030, 2034), sharing=True),
    Case("shared_inland", (2030, 2034), ("DE", "FR", "CH"), sharing=True),
    Case("late_first", (2034, 2038), delay=True),
    Case("unused_service", (2034, 2038), delay=True, unused_service=True),
    Case(
        "coupled_application",
        (2034, 2038),
        delay=True,
        unused_service=True,
        same_reference=APP,
    ),
    Case(
        "coupled_allocation",
        (2034, 2038),
        delay=True,
        unused_service=True,
        same_reference=BRIDGE,
    ),
    Case("growth_4y", (2034, 2038)),
    Case("growth_2y", (2032, 2034, 2036)),
    Case("parent_2030", (2026, 2030), parent=True),
)


def build(case):
    """Write production inputs with price support and synthetic local storage."""
    import build_and_run as fixture
    from zen_creator.utils.settings import ModelSet

    from zen_europe.model_creator import DATA_PATH

    models = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    settings = models.settings_patch(PARENT if case.parent else COMPARISON)

    def configure(model, source, coeff):
        kiln = model.elements[KILN]
        app = model.elements[APP]
        bridge = model.elements[BRIDGE]
        assert kiln.reference_carrier.default_value == ["limestone"]
        for tech in (app, bridge):
            assert tech.reference_carrier.default_value == [MARINE_HYDRATE]

        h = model.elements["hydrogen"]
        h.demand.set_data(default_value=100, unit="MW", source=source)
        h.availability_import.set_data(default_value=math.inf, unit="MW", source=source)
        h.price_import.set_data(default_value=10_000, unit="Euro/MWh", source=source)
        model.energy_system.price_carbon_emissions.set_data(
            default_value=2_000, unit="Euro/ton", source=source
        )
        model.energy_system.set_edges.set_data(
            df=pd.DataFrame(
                {"node_from": ["DE"], "node_to": ["FR"]},
                index=pd.Index(["DE-FR"], name="edge"),
            ),
            source=source,
        )
        storage_limits = {"DE": 80, "FR": 0, "CH": 80}
        if case.sharing:
            # Each coastal storage outlet can support only 75% of the first allowance.
            cap = FOUR_YEAR_TPH / coeff["limestone"] * 0.95 * 0.75 * coeff["carbon"]
            storage_limits |= {"DE": cap, "FR": cap}
        model.elements[STORAGE].capacity_limit.set_data(
            df=pd.Series(
                {node: storage_limits[node] for node in case.nodes},
                name="capacity_limit",
            ).rename_axis("node"),
            unit="tCO2/h",
            source=source,
        )

        if case.delay:
            limit = kiln.capacity_limit.df.copy()
            limit.loc[(slice(None), case.years[0])] = 0
            kiln.capacity_limit.set_data(df=limit, source=source)
        if case.unused_service:
            # Install large idle capacity at DE in the first period. A binding
            # upper limit makes the counterfactual market-share contribution exact.
            for tech in (bridge, app):
                for attr in (tech.capacity_limit, tech.capacity_lower_limit):
                    attr.set_data(
                        df=pd.Series(
                            {
                                node: SERVICE_TPH if node == "DE" else 0
                                for node in case.nodes
                            },
                            name=attr.name,
                        ).rename_axis("node"),
                        unit="tproduct/h",
                        source=source,
                    )
        if case.same_reference:
            # Counterfactual only: put the idle service into the limestone
            # market with a mock 1:1 co-input. Keep its hydrate flows intact.
            service = model.elements[case.same_reference]
            service.reference_carrier.set_data(
                default_value=["limestone"], source=source
            )
            service.input_carrier.set_data(
                default_value=[*service.input_carrier.default_value, "limestone"],
                source=source,
            )
            service.conversion_factor.set_data(
                default_value=[
                    *service.conversion_factor.default_value,
                    {MARINE_HYDRATE: {"default_value": 1, "unit": "tproduct/tproduct"}},
                ],
                source=source,
            )

    structure = {
        "set_carriers": [
            "limestone",
            HYDRATE,
            MARINE_HYDRATE,
            "carbon",
            "hydrogen",
            "olivine",
        ],
        "set_conversion_technologies": [KILN, BRIDGE, APP, ELECTRO],
    }
    return fixture.build(
        case.name,
        force=False,
        nodes=case.nodes,
        years=case.years,
        settings_patch={
            "structure": structure,
            "liming_oae": settings.get("liming_oae", {}),
            "electrochemical_oae": settings["electrochemical_oae"],
        },
        configure=configure,
    )


def check(payload):
    """Compare saved additions, flows, costs and emissions with physical balances."""
    import numpy as np
    import xarray as xr

    case = next(case for case in CASES if case.name == payload["case"])
    c = payload["coefficients"]
    result = Path(payload["result"])
    sequence = json.loads((result / "dict_all_sequence_time_steps.json").read_text())
    year_steps = [
        sequence["time_steps_year2operation"][str(y)] for y in range(len(case.years))
    ]
    assert all(len(steps) == 1 for steps in year_steps)
    steps = xr.DataArray([step[0] for step in year_steps], dims="set_years")

    def close(actual, expected):
        np.testing.assert_allclose(actual, expected, rtol=1e-6, atol=1e-6)

    with (
        xr.open_dataset(result / "variables.nc") as ds,
        xr.open_dataset(result / "parameters.nc") as params,
    ):
        close(params.time_steps_operation_duration, HOURS)

        def capacity(data, variable, tech):
            return (
                data[variable]
                .sel(
                    set_technologies=tech,
                    set_capacity_types="power",
                    set_location=list(case.nodes),
                )
                .fillna(0)
                .values
                * 1000
            )

        def flow(direction, tech, carrier, scale=1000):
            return (
                ds[f"flow_conversion_{direction}"]
                .sel(
                    set_conversion_technologies=tech,
                    set_nodes=list(case.nodes),
                    set_time_steps_operation=steps,
                    **{f"set_{direction}_carriers": carrier},
                )
                .transpose("set_nodes", "set_years")
                .fillna(0)
                .values
                * scale
            )

        kiln_add = capacity(ds, "capacity_addition", KILN)
        electro_add = capacity(ds, "capacity_addition", ELECTRO)
        produced = flow("output", KILN, HYDRATE)
        rock = flow("input", ELECTRO, "olivine")
        applied = flow("input", APP, MARINE_HYDRATE)
        bridge_in = flow("input", BRIDGE, HYDRATE)
        bridge_out = flow("output", BRIDGE, MARINE_HYDRATE)
        close(applied, produced)
        close(bridge_in, applied)
        close(bridge_out, bridge_in)
        close(flow("input", APP, "diesel", 1), applied * c["diesel"])
        close(flow("input", APP, "truck_mileage", 1e6), applied * 100)
        close(flow("input", KILN, "limestone"), produced * c["limestone"])
        close(flow("input", KILN, "electricity", 1), produced * c["electricity"])
        close(flow("input", KILN, "natural_gas", 1), produced * c["natural_gas"])
        captured = flow("output", KILN, "carbon")
        close(captured, produced * c["carbon"])
        close(flow("input", STORAGE, "carbon"), captured)
        close(capacity(ds, "capacity_investment", KILN), kiln_add)
        close(capacity(ds, "capacity_investment", ELECTRO), electro_add)
        for tech in (KILN, APP, BRIDGE, ELECTRO):
            for attribute in (
                "capacity_existing",
                "capacity_investment_existing",
                "construction_time",
            ):
                close(params[attribute].sel(set_technologies=tech).fillna(0), 0)
        assert math.isinf(params.knowledge_spillover_rate.item())

        if not case.parent:
            close(params.max_diffusion_rate.sel(set_technologies=KILN), 0.045)
            close(produced * c["limestone"], capacity(ds, "capacity", KILN) * 0.95)
            allowance = FOUR_YEAR_TPH * case.interval / 4
            per_node = params.capacity_addition_unbounded.sel(set_technologies=KILN)
            close(per_node.item() * 1000 * len(case.nodes), allowance)
            growth = (1.045**case.interval - 1) * allowance
            expected = [
                0 if year < 2034 else allowance + (growth if year > 2034 else 0)
                for year in case.years
            ]
            if case.delay:
                extra = params.market_share_unbounded.item() * SERVICE_TPH
                assert extra > 0
                expected = [0, allowance + (extra if case.same_reference else 0)]
            close(kiln_add.sum(axis=0), expected)
            if case.sharing:
                assert (kiln_add[:2, -1] > 0).all()
            else:
                close(kiln_add[1:], 0)

            for i, year in enumerate(case.years):
                if year < 2034:
                    for tech in (KILN, APP, ELECTRO):
                        close(capacity(params, "capacity_limit", tech)[:, i], 0)
                        close(capacity(ds, "capacity_investment", tech)[:, i], 0)
                    close(applied[:, i], 0)
                    close(rock[:, i], 0)
                    close(electro_add[:, i], 0)
            assert applied[:, -1].sum() > 0 and rock[:, -1].sum() > 0
            close(electro_add.sum(axis=0)[case.years.index(2034)], ELECTRO_TPH)
        else:
            assert np.isposinf(
                params.max_diffusion_rate.sel(set_technologies=KILN)
            ).all()
            close(electro_add.sum(axis=0), [0, ELECTRO_TPH])
            assert applied[:, 0].sum() > 0 and rock[:, 1].sum() > 0
            close(rock[:, 0], 0)

        if "CH" in case.nodes:
            inland = case.nodes.index("CH")
            for values in (kiln_add, electro_add, applied, rock):
                close(values[inland], 0)
        if case.unused_service:
            for tech, service in ((APP, applied), (BRIDGE, bridge_in)):
                close(capacity(ds, "capacity", tech)[0, 0], SERVICE_TPH)
                close(capacity(ds, "capacity_previous", tech)[0, 1], SERVICE_TPH)
                close(service[:, 0], 0)

        for tech, expected in (
            (
                KILN,
                capacity(ds, "capacity", KILN)
                / c["limestone"]
                * c["production_fixed_opex"]
                + produced * HOURS * c["production_variable_opex"],
            ),
            (APP, applied * HOURS * c["application_variable_opex"]),
            (BRIDGE, np.zeros_like(applied)),
        ):
            saved = ds.cost_opex_yearly.sel(
                set_technologies=tech, set_location=list(case.nodes)
            )
            close(saved.fillna(0) * 1e6, expected)
        close(ds.cost_capex_overnight.sel(set_technologies=BRIDGE).fillna(0), 0)

        electro_power = flow("input", ELECTRO, "electricity")
        close(electro_power, rock * 2.5 / 1.5)
        close(flow("output", ELECTRO, "hydrogen"), rock * 0.6216)
        expected_imports = (
            len(case.nodes) * 0.001 * 0.1
            + (
                produced
                * (c["electricity"] * 0.1 + c["natural_gas"] * c["gas_ci"])
                * 1000
                + applied * (c["diesel"] * 1000 * 0.267 + 100 * 0.0001)
                + electro_power * 0.1
                + rock * 100 * 0.0001
            ).sum(axis=0)
        ) * HOURS
        expected_technology = (
            produced * c["process"] - captured - applied * c["removal"] - rock / 1.5
        ).sum(axis=0) * HOURS
        close(ds.carbon_emissions_carrier_total * 1e6, expected_imports)
        close(ds.carbon_emissions_technology_total * 1e6, expected_technology)
        close(ds.carbon_emissions_annual * 1e6, expected_imports + expected_technology)

        print(
            json.dumps(
                {
                    "case": case.name,
                    "years": case.years,
                    "liming_addition_t_limestone_per_h": kiln_add.sum(axis=0).tolist(),
                    "electrochemical_addition_tph": electro_add.sum(axis=0).tolist(),
                    "application_tph": applied.sum(axis=0).tolist(),
                    "captured_tco2_per_year": (captured.sum(axis=0) * HOURS).tolist(),
                }
            ),
            flush=True,
        )


def main():
    """Generate and solve fixtures, then check results in the solver environment."""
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
    for case in CASES:
        dataset, coefficients = build(case)
        saved = fixture.solve_dataset(dataset, executable=solver)
        payload = fixture.OUTPUT / (case.name + "-check.json")
        payload.write_text(
            json.dumps(
                {
                    "case": case.name,
                    "result": str(saved),
                    "coefficients": coefficients,
                }
            )
        )
        subprocess.run(
            [str(solver.parent / "python"), __file__, str(payload), "--check"],
            check=True,
        )


if __name__ == "__main__":
    main()

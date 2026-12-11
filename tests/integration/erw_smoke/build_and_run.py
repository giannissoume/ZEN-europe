"""Generate real ERW elements and check a tiny ordinary ZEN-garden solve.

Only the energy-system boundary and electricity/diesel/freight imports are
synthetic. Basalt carriers and technologies are built and written by the
production classes through ZEN-creator, without rewriting their attributes.
Forced application and synthetic biochar imports are confined to test copies.
Nonzero service emissions test gross uptake separately from net emissions.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import pandas as pd
import yaml

LEGACY_DATA = DATA_PATH.parent / "tests" / "fixtures" / "legacy"

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUTPUT = HERE / "outputs"
NODE = "CH"
FORCED_RATE_T_PER_H = 1.0


def _write_yaml(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def check_variant_registration() -> None:
    """Resolve all four ERW variants without downloading sector data."""
    from zen_creator import Model
    from zen_creator.utils.settings import ModelSet, Settings

    from zen_europe.model_creator import DATA_PATH

    variants = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    for name in ("erw_only", "bcr_erw", "erw_oae", "bcr_erw_oae"):
        settings = Settings.load_from_yaml(
            LEGACY_DATA / "zen_europe_config.yaml", patch=variants.settings_patch(name)
        )
        model = Model.from_config(
            LEGACY_DATA / "zen_europe_config.yaml", settings=settings
        )
        assert "basalt_grinding" in model.elements
        assert "basalt" in model.elements and "ground_basalt" in model.elements
        assert "basalt_application" in model.elements
        assert ("biochar_application" in model.elements) == name.startswith("bcr_")
        assert ("lime_ocean_application" in model.elements) == ("oae" in name)
        assert "pyrolysis" in model.elements
        assert sum(c.name == "diesel" for c in model.carriers.values()) == 1
    print("All four ERW variants resolve with the intended application switches.")


def build_dataset(
    name: str,
    *,
    enabled: bool = True,
    force: bool = True,
    above_limit: bool = False,
    include_biochar: bool = False,
    biochar_above_limit: bool = False,
    nodes: tuple[str, ...] = (NODE,),
    last_year: int = 2026,
    interval: int = 1,
    operating_steps: int = 1,
    basalt_erw: dict | None = None,
    configure=None,
):
    """Build and write the real ERW classes, with small test-only boundaries."""
    from zen_creator import AssumptionInformation, Dataset, DatasetCollection
    from zen_creator.elements.carriers.carrier import GenericCarrier

    from zen_europe.model_creator import DATA_PATH, ZenEuropeModel

    Dataset._registries.clear()
    DatasetCollection._registries.clear()
    config = yaml.safe_load((LEGACY_DATA / "zen_europe_config.yaml").read_text())
    config["source_path"] = str(DATA_PATH / "raw_data")
    config["settings"] = {
        "time": {
            "reference_year": 2026,
            "last_year": last_year,
            "interval_between_years": interval,
        },
        "region": {"set_nodes": list(nodes)},
        "basalt_erw": basalt_erw or {},
        "structure": {
            "energy_system": "",
            "set_sectors": [],
            "set_carriers": ["basalt", "ground_basalt"],
            "set_conversion_technologies": (
                ["basalt_grinding", "basalt_application"]
                if enabled
                else ["basalt_grinding"]
            ),
        },
    }
    config["system"] = {
        "total_hours_per_year": 8760,
        "unaggregated_time_steps_per_year": 8760,
        "aggregated_time_steps_per_year": operating_steps,
        "conduct_time_series_aggregation": True,
        "use_rolling_horizon": False,
    }
    if include_biochar:
        config["settings"]["structure"]["set_carriers"].append(
            "biochar_for_application"
        )
        config["settings"]["structure"]["set_conversion_technologies"].append(
            "biochar_application"
        )
    # GenericEnergySystem needs explicit nodes and edges; no fabricated links.
    config["solver"] = {
        "name": "gurobi",
        "run_diagnostics": True,
        "save_parameters": True,
        "solver_options": {"DualReductions": 0},
    }
    config["analysis"] = {"overwrite_output": True, "earliest_year_of_data": 2026}
    path = OUTPUT / "generation" / f"{name}.yaml"
    _write_yaml(path, config)
    model = ZenEuropeModel.from_config(path)
    model.name = name
    model.output_folder = OUTPUT / "generated"
    source = AssumptionInformation(
        description="Isolated ERW functionality fixture; not production assumptions."
    )
    model.energy_system.set_nodes.set_data(
        df=pd.DataFrame({"lon": 8.2, "lat": 46.8}, index=pd.Index(nodes, name="node")),
        source=source,
    )
    model.energy_system.set_edges.set_data(
        df=pd.DataFrame(
            columns=["node_from", "node_to"], index=pd.Index([], name="edge")
        ),
        source=source,
    )
    # Import services here only; production uses the real electricity/freight sectors.
    for name_carrier, power, energy, price, intensity in (
        ("electricity", "GW", "GWh", 50000.0, 100.0),
        ("diesel", "GW", "GWh", 80000.0, 267.0),
        ("truck_mileage", "tkm/h", "tkm", 0.1, 0.0001),
    ):
        carrier = GenericCarrier(name_carrier, model, power_unit=power)
        carrier.availability_import.set_data(
            default_value=math.inf, unit=power, source=source
        )
        carrier.price_import.set_data(
            default_value=price, unit=f"Euro/{energy}", source=source
        )
        carrier.carbon_intensity_carrier_import.set_data(
            default_value=intensity, unit=f"ton/{energy}", source=source
        )
        if name_carrier == "electricity":
            # A small background demand avoids an all-zero RHS in the disabled case.
            carrier.demand.set_data(default_value=0.001, unit=power, source=source)
        model.elements[name_carrier] = carrier
    model.build()
    from zen_europe.datasets.datasets.financial.ECB import ECBDollar2Euro, ECBInflation

    money = ECBDollar2Euro(model.source_path).get_dollar2euro(2023) * (
        ECBInflation(model.source_path).get_inflation_rate(2023, 2025)
    )
    coefficients = {
        "enabled": enabled,
        "forced_rate": 0.0,
        "money_factor": money,
    }
    if enabled:
        app = model.elements["basalt_application"]
        limit = float(app.capacity_limit.df.loc[NODE])
        rate = (limit * 1.01 if above_limit else FORCED_RATE_T_PER_H) if force else 0.0
        app.capacity_lower_limit.set_data(
            default_value=rate, unit="tproduct/h", source=source
        )
        app.min_full_load_hours_fraction.set_data(
            default_value=1.0 if force else 0.0, source=source
        )
        grinding = model.elements["basalt_grinding"]
        apply_cf = {
            k: v["default_value"]
            for row in app.conversion_factor.default_value
            for k, v in row.items()
        }
        grind_cf = {
            k: v["default_value"]
            for row in grinding.conversion_factor.default_value
            for k, v in row.items()
        }
        coefficients.update(
            {
                "forced_rate": rate,
                "capacity_limit": limit,
                "electricity_gwh_per_t": grind_cf["electricity"],
                "diesel_gwh_per_t": apply_cf["diesel"],
                "delivery_tkm_per_t": apply_cf["truck_mileage"],
                "removal_tco2_per_t": -float(
                    app.carbon_intensity_technology.default_value
                ),
            }
        )
        if not model.settings.basalt_erw.use_delayed_removal:
            from zen_europe.datasets.datasets.technology.cobo_field_weathering import (
                CoboFieldWeathering,
            )

            assert math.isclose(
                coefficients["removal_tco2_per_t"],
                CoboFieldWeathering.REMOVAL_POTENTIAL,
            )
    if include_biochar:
        # Isolate downstream delivery/land accounting from pyrolysis in this test.
        # The production biochar carrier still prohibits imports.
        from zen_europe.utils.constants import Constants

        biochar = model.elements["biochar_for_application"]
        biochar.availability_import.set_data(
            default_value=math.inf, unit="MW", source=source
        )
        biochar.price_import.set_data(default_value=50, unit="Euro/MWh", source=source)
        app = model.elements["biochar_application"]
        biochar_limit = float(app.capacity_limit.df.loc[NODE])
        biochar_rate = (
            biochar_limit * 1.01
            if biochar_above_limit
            else Constants.BIOCHAR_GWH_PER_TON * 1000
        )
        app.capacity_lower_limit.set_data(
            default_value=biochar_rate, unit="MW", source=source
        )
        app.min_full_load_hours_fraction.set_data(
            default_value=1.0 if force else 0.0, source=source
        )
        coefficients["biochar_forced_mw"] = biochar_rate
        coefficients["biochar_limit_mw"] = biochar_limit
    if configure is not None:
        configure(model, source)
    model.write()
    # The solver expects these empty containers even in a conversion-only fixture.
    for subset in (
        "set_storage_technologies",
        "set_transport_technologies",
        "set_retrofitting_technologies",
    ):
        (model.output_path / "set_technologies" / subset).mkdir(exist_ok=True)
    return model.output_path, coefficients


def run_cli(
    dataset: Path,
    config: Path | None = None,
    executable: Path | None = None,
):
    """Run the solver with its paired configuration, or an explicit override."""
    executable = executable or ROOT.parent / ".conda/zen-solve/bin/zen-garden"
    paired = dataset / "config.yaml"
    use_paired = config is None and paired.is_file()
    if config is None:
        config = paired if use_paired else dataset.parent / "config.yaml"
    dataset_override = [] if use_paired else ["--dataset", str(dataset)]
    result_root = OUTPUT / "solves" / dataset.name
    result_root.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            str(executable),
            "--config",
            str(config),
            *dataset_override,
            "--folder_output",
            str(result_root),
        ],
        text=True,
        capture_output=True,
    )
    return completed, result_root / dataset.name


def solve(
    dataset: Path,
    *,
    infeasible: bool = False,
    executable: Path | None = None,
) -> Path:
    """Use the standard CLI and require the expected solver outcome."""
    completed, saved = run_cli(dataset, executable=executable)
    log = completed.stdout + "\n" + completed.stderr
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / f"{dataset.name}.log").write_text(log)
    if infeasible:
        if "Optimization: infeasible" not in log or "infeasible_or_unbounded" in log:
            raise AssertionError(
                f"Expected a confirmed infeasible model; inspect {dataset.name}.log"
            )
    else:
        if completed.returncode != 0:
            raise RuntimeError(log[-8000:])
        bench = json.loads((saved / "benchmarking.json").read_text())
        assert bench["solver_status"] == 2, bench
    return saved


def check_results(result: Path, coefficients: dict) -> dict:
    """Read actual saved production-unit flows and carbon accounting."""
    python = ROOT.parent / ".conda/zen-solve/bin/python"
    payload = {"result_dir": str(result), "coeffs": coefficients, "node": NODE}
    path = result / "smoke_check_payload.json"
    path.write_text(json.dumps(payload))
    completed = subprocess.run(
        [str(python), str(HERE / "check_saved_results.py"), str(path)],
        text=True,
        capture_output=True,
    )
    if completed.returncode != 0:
        raise AssertionError(completed.stdout + completed.stderr)
    print(completed.stdout)
    return json.loads(completed.stdout)


def check_coapplication() -> dict:
    """Check two independent limits, delivery and the production BCR credit."""
    dataset, coefficients = build_dataset("coapplication", include_biochar=True)
    result = solve(dataset)
    check_results(result, coefficients)
    python = ROOT.parent / ".conda/zen-solve/bin/python"
    payload = {"result_dir": str(result), "coeffs": coefficients, "node": NODE}
    path = result / "coapplication_payload.json"
    path.write_text(json.dumps(payload))
    subprocess.run(
        [str(python), str(HERE / "check_coapplication.py"), str(path)], check=True
    )
    dataset, _ = build_dataset(
        "bcr_above_land_limit", include_biochar=True, biochar_above_limit=True
    )
    solve(dataset, infeasible=True)
    # Binding both separate land ceilings simultaneously rules out an implicit
    # exclusive-hectare constraint. No actual source parameters are changed.
    dataset, coefficients = build_dataset(
        "coapplication_at_limits", include_biochar=True
    )
    for technology, unit in (
        ("basalt_application", "tproduct/h"),
        ("biochar_application", "MW"),
    ):
        folder = dataset / "set_technologies/set_conversion_technologies" / technology
        values = yaml.safe_load((folder / "attributes.yaml").read_text())
        capacity_csv = pd.read_csv(folder / "capacity_limit.csv", index_col=0)
        cap = float(capacity_csv.iloc[0, 0])
        values["capacity_lower_limit"] = {"default_value": cap, "unit": unit}
        _write_yaml(folder / "attributes.yaml", values)
        if technology == "basalt_application":
            coefficients["forced_rate"] = cap
        else:
            coefficients["biochar_forced_mw"] = cap
    result = solve(dataset)
    check_results(result, coefficients)
    payload = {"result_dir": str(result), "coeffs": coefficients, "node": NODE}
    path = result / "coapplication_payload.json"
    path.write_text(json.dumps(payload))
    subprocess.run(
        [str(python), str(HERE / "check_coapplication.py"), str(path)], check=True
    )
    return {
        "active_case": "optimal; both pathways active on the same country area",
        "bcr_above_limit": "infeasible",
        "both_at_independent_limits": "optimal",
    }


def main() -> None:
    check_variant_registration()
    dataset, coefficients = build_dataset("erw_enabled")
    summary = check_results(solve(dataset), coefficients)
    dataset, coefficients = build_dataset("erw_zero", force=False)
    zero = check_results(solve(dataset), coefficients)
    dataset, coefficients = build_dataset("erw_disabled", enabled=False)
    disabled = check_results(solve(dataset), coefficients)
    dataset, _ = build_dataset("erw_above_land_limit", above_limit=True)
    solve(dataset, infeasible=True)
    coapp = check_coapplication()
    summary["coapplication"] = coapp
    summary["zero_case"] = zero
    summary["disabled_case_results"] = disabled
    summary.update(
        disabled_case="optimal; no activity or removal", land_limit_case="infeasible"
    )
    (OUTPUT / "validation_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n"
    )
    print("All generated ERW checks passed, including the land-ceiling boundary.")


if __name__ == "__main__":
    main()

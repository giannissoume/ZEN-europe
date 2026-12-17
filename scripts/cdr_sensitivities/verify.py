"""Load each sensitivity with ZEN-garden and compare its effective inputs."""

import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from prepare import CONVERSIONS, ERW_PLUGIN, PARENTS, REPO, REPORT
from zen_garden.config import Config
from zen_garden.input.scenario_utils import ScenarioUtils
from zen_garden.model.schema import ModelSchema
from zen_garden.plugin_system.events import Event, EventPublisher
from zen_garden.plugin_system.loader import register_plugins
from zen_garden.workflow.optimization_workflow import OptimizationWorkflow

CHECKS = {
    "S1": {"biochar_to_hard_coal": ["conversion_factor"]},
    "S3": {
        "basalt_grinding": ["capex_specific_conversion", "opex_specific_fixed"],
        "basalt_application": ["capacity_limit"],
    },
    "S4": {
        "lime_production_ccs": [
            "capacity_limit",
            "max_diffusion_rate",
            "capex_specific_conversion",
            "opex_specific_fixed",
        ],
        "lime_ocean_application": ["capacity_limit"],
    },
    "S5": {
        "seawater_mineralization": [
            "conversion_factor",
            "carbon_intensity_technology",
            "max_diffusion_rate",
            "capacity_limit",
            "capex_specific_conversion",
            "opex_specific_fixed",
        ],
        "olivine": ["price_import"],
    },
}


def read_inputs(dataset, config_path, parent, scenario_index=None, name=""):
    config = Config.from_file(config_path, dataset_path=dataset)
    config.validate_configurations()
    register_plugins(config)
    schema = ModelSchema(config)
    EventPublisher.trigger(Event.after_model_schema_creation, model_schema=schema)
    indices = None if scenario_index is None else [scenario_index]
    names, scenarios = ScenarioUtils.get_scenarios(config, indices)
    if list(names) != [name]:
        raise ValueError(f"{dataset}: selected {list(names)}, expected {[name]}.")
    workflow = OptimizationWorkflow(schema, list(scenarios)[0])
    workflow.load_data()
    inputs = {}
    for element, fields in CHECKS[parent].items():
        member = workflow.element_registry.get_element_by_name(element)
        inputs[element] = {
            field: member.raw_time_series[field]
            if field in member.raw_time_series
            else getattr(member, field)
            for field in fields
        }
    return inputs, workflow.config.plugins


def expected_value(dataset, element, field, reference, rule):
    if "value" in rule:
        kind = "set_carriers" if element == "olivine" else CONVERSIONS
        source = dataset / kind / element / "attributes.yaml"
        before = yaml.safe_load(source.read_text())[field]["default_value"]
        return reference * (rule["value"] / before)
    return reference * rule.get("file_op", rule.get("default_op", 1))


def verify(batch, parent):
    plan = yaml.safe_load((batch / "cdr_sensitivities.yaml").read_text())[parent]
    baseline = REPORT / PARENTS[parent] / "inputs" / parent
    base, plugins = read_inputs(baseline, baseline / "config.yaml", parent)
    system = yaml.safe_load((baseline / "system.yaml").read_text())
    task_indices = {}
    for row in (batch / "cases.tsv").read_text().splitlines():
        case, case_parent, index = row.split("\t")
        if case_parent == parent:
            task_indices[case] = int(index)
    if set(task_indices) != set(plan):
        raise ValueError(f"The task list and sensitivity plan disagree for {parent}.")
    for case, changes in plan.items():
        index = task_indices[case]
        dataset = batch / "inputs" / parent
        inputs, plugins_loaded = read_inputs(
            dataset, batch / "config" / f"{case}.yaml", parent, index, case
        )
        expected_plugins = {name: values.copy() for name, values in plugins.items()}
        multiplier = changes.get("erw_rate_multiplier")
        if multiplier:
            curve = expected_plugins[ERW_PLUGIN]
            curve["annual_fraction"] = 1 - (1 - curve["annual_fraction"]) ** multiplier
        electrochemical = changes.get("electrochemical_oae", {})
        if electrochemical.get("use_olivine_cap"):
            override = electrochemical.get("olivine_cap_mt_per_year")
            if override is None:
                benchmark = pd.read_csv(
                    REPO
                    / "data/raw_data/03-technology/electrochemical_oae"
                    / "commercial_olivine_production.csv"
                )["commercial_olivine_mt_per_year"].item()
                cap = {
                    "cap_t_per_year": benchmark * 1e6,
                    "basis": "global_commercial_olivine_2017",
                    "source_doi": "10.1088/1748-9326/ad4efb",
                }
            else:
                cap = {
                    "cap_t_per_year": override * 1e6,
                    "basis": "scenario_override",
                    "source_doi": None,
                }
            expected_plugins["zen_europe_olivine_cap"] = cap
        if plugins_loaded != expected_plugins:
            raise ValueError(f"Unexpected plugin configuration for {case}.")
        for element, fields in base.items():
            for field, reference in fields.items():
                actual = inputs[element][field]
                rule = changes.get(element, {}).get(field, {})
                expected = expected_value(dataset, element, field, reference, rule)
                loss = electrochemical.get("discharge_loss_fraction")
                if loss is not None and field == "carbon_intensity_technology":
                    expected = reference * (1 - loss)
                start_setting = {
                    "seawater_mineralization": "mineralisation_first_year",
                    "lime_production_ccs": "liming_first_year",
                    "lime_ocean_application": "liming_first_year",
                }.get(element)
                if field == "capacity_limit" and start_setting in changes:
                    first = changes[start_setting]
                    years = reference.index.get_level_values("year")
                    if years.max() < system["reference_year"]:
                        years = (
                            system["reference_year"]
                            + system["interval_between_years"] * years
                        )
                    expected = reference.where(years >= first, 0)
                if isinstance(expected, pd.Series):
                    if not actual.index.equals(expected.index):
                        raise ValueError(f"Index mismatch for {case} {element}.{field}")
                    np.testing.assert_allclose(actual, expected, rtol=1e-9, atol=1e-12)
                elif not math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12):
                    raise ValueError(
                        f"{case} {element}.{field}: {actual} != {expected}"
                    )
        print(f"{case}: scenario index and effective input checks passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("parent", choices=list(PARENTS))
    args = parser.parse_args()
    verify(args.batch.resolve(), args.parent)

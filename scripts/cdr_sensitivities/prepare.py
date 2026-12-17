"""Build the sensitivity batch from checksum-verified report input bundles."""

import argparse
import csv
import hashlib
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

REPO = Path(__file__).resolve().parents[2]
REPORT = REPO.parent / "euler-runs-report"
PLAN = REPO / "data" / "cdr_sensitivities.yaml"
PARENTS = {
    "S1": "core-50x2-s1-s4",
    "S3": "core-50x2-s1-s4",
    "S4": "core-50x2-s1-s4",
    "S5": "core-50x2",
}
CONVERSIONS = Path("set_technologies/set_conversion_technologies")
ERW_PLUGIN = "zen_europe_erw_timing"
MINERALISATION = "seawater_mineralization"


def load_yaml(path):
    return yaml.safe_load(path.read_text())


def write_yaml(path, data):
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy_parent(parent, output):
    source = REPORT / PARENTS[parent]
    folder = Path("inputs") / parent
    verified = {}
    for line in (source / "inputs.sha256").read_text().splitlines():
        checksum, name = line.split(maxsplit=1)
        path = Path(name)
        if path.is_relative_to(folder):
            if digest(source / path) != checksum:
                raise ValueError(f"Input changed since the report run: {source / path}")
            verified[path.relative_to(folder)] = checksum
    input_path = source / folder
    files = {p.relative_to(input_path) for p in input_path.rglob("*") if p.is_file()}
    if not verified or files != verified.keys():
        raise ValueError(f"Checksum inventory does not match the files for {parent}.")
    shutil.copytree(input_path, output / folder)
    return verified


def discharge_loss_overlay(name, settings, reference):
    """Evaluate S5 with the generator's discharge-loss setting."""
    from zen_creator.utils.settings import ModelSet, Settings

    from zen_europe.datasets.dataset_collections import electrochemical_oae_parameters
    from zen_europe.model_creator import ZenEuropeModel

    source_config = REPORT / PARENTS["S5"] / "config"
    models = load_yaml(source_config / "models.yaml")
    models["models"][name] = {
        "extends": "S5",
        "settings": {"electrochemical_oae": settings},
    }
    generation = load_yaml(source_config / "zen_europe_config.yaml")
    generation["source_path"] = str(REPO / "data" / "raw_data")
    with TemporaryDirectory() as directory:
        location = Path(directory)
        write_yaml(location / "models.yaml", models)
        write_yaml(location / "zen_europe_config.yaml", generation)
        config_path = location / "zen_europe_config.yaml"
        patch = ModelSet.load_from_yaml(location / "models.yaml").settings_patch(name)
        model = ZenEuropeModel.from_config(
            config_path, settings=Settings.load_from_yaml(config_path, patch=patch)
        )
        technology = model.conversion_technologies[MINERALISATION]
        collection = electrochemical_oae_parameters.ElectrochemicalOaeParameters
        attribute = collection(model.source_path).get_carbon_intensity(technology)
        expected = reference["default_value"] * (
            1 - settings["discharge_loss_fraction"]
        )
        # The generator may write the same energy unit as MW times hours.
        generated_unit = attribute.unit.replace("(MW*h)", "MWh")
        if (
            generated_unit != reference["unit"]
            or abs(attribute.default_value - expected) > 1e-12
        ):
            raise ValueError(
                f"Generated removal credit {attribute.default_value} {attribute.unit} "
                f"does not match the expected {expected} {reference['unit']}."
            )
        return attribute.default_value


def delay_capacity(folder, scenario, technology, first_year):
    """Zero the archived capacity limits before the new first build year."""
    location = folder / CONVERSIONS / technology
    with (location / "capacity_limit.csv").open(newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        fields = reader.fieldnames
    for row in rows:
        if int(row["year"]) < first_year:
            row["capacity_limit"] = "0.0"
    basename = f"capacity_limit_{scenario}"
    with (location / f"{basename}.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return {"file": basename}


def apply_scenario(folder, name, changes, config):
    """Write scenario-specific files and convert settings to solver overlays."""
    if "erw_rate_multiplier" in changes:
        multiplier = changes.pop("erw_rate_multiplier")
        plugin = config["plugins"][ERW_PLUGIN]
        plugin["annual_fraction"] = 1 - (1 - plugin["annual_fraction"]) ** multiplier
    for key, technologies in (
        ("mineralisation_first_year", (MINERALISATION,)),
        ("liming_first_year", ("lime_production_ccs", "lime_ocean_application")),
    ):
        if key in changes:
            year = changes.pop(key)
            for technology in technologies:
                overlay = delay_capacity(folder, name, technology, year)
                changes.setdefault(technology, {})["capacity_limit"] = overlay
    if "electrochemical_oae" in changes:
        from zen_europe.settings.electrochemical_oae import (
            OLIVINE_CAP_PLUGIN,
            ElectrochemicalOaeSettings,
        )

        settings = changes.pop("electrochemical_oae")
        options = ElectrochemicalOaeSettings.model_validate(settings)
        if options.use_olivine_cap:
            config["plugins"][OLIVINE_CAP_PLUGIN] = options.olivine_cap_config(
                REPO / "data" / "raw_data"
            )
        if "discharge_loss_fraction" in settings:
            source = folder / CONVERSIONS / MINERALISATION / "attributes.yaml"
            reference = load_yaml(source)["carbon_intensity_technology"]
            value = discharge_loss_overlay(name, settings, reference)
            changes.setdefault(MINERALISATION, {})["carbon_intensity_technology"] = {
                "value": value
            }

    for element, parameters in changes.items():
        kind = Path("set_carriers") if element == "olivine" else CONVERSIONS
        location = folder / kind / element
        originals = load_yaml(location / "attributes.yaml")
        replacements = {}
        for name_of_param, override in parameters.items():
            if "value" in override:
                value = override.pop("value")
                replacements[name_of_param] = originals[name_of_param] | {
                    "default_value": value,
                }
                override["default"] = f"attributes_{name}"
            csv_file = location / f"{name_of_param}.csv"
            if "default_op" in override and csv_file.exists():
                raise ValueError(
                    f"{csv_file} requires a file_op for its tabular values."
                )
        if replacements:
            write_yaml(location / f"attributes_{name}.yaml", replacements)


def prepare(output, plan_path=PLAN, plugin_wheel=None, plugin_revision=None):
    """Create a new batch folder without modifying the archived parent datasets."""
    output.mkdir(parents=True)
    (output / "config").mkdir()
    plan = load_yaml(plan_path)
    capped_cases = any(
        changes.get("electrochemical_oae", {}).get("use_olivine_cap")
        for scenarios in plan.values()
        for changes in scenarios.values()
    )
    if capped_cases and (plugin_wheel is None or plugin_revision is None):
        raise ValueError(
            "Capped cases require the tested plugin wheel and its revision."
        )
    tasks = []
    provenance = {}
    for parent, scenarios in plan.items():
        original_hashes = copy_parent(parent, output)
        folder = output / "inputs" / parent
        if (folder / "scenarios.yaml").exists():
            raise ValueError(f"{parent} already includes scenario overlays.")
        system = load_yaml(folder / "system.yaml")
        # The Results loader treats one metadata entry as a non-scenario
        # output. Keep the reference entry for single-case batches, but
        # exclude it from cases.tsv so it does not solve again.
        include_reference = len(scenarios) == 1
        system.update(
            conduct_scenario_analysis=True, run_default_scenario=include_reference
        )
        write_yaml(folder / "system.yaml", system)
        provenance[parent] = {
            "source": f"{PARENTS[parent]}/inputs/{parent}",
            "inventory_sha256": digest(REPORT / PARENTS[parent] / "inputs.sha256"),
            "system_sha256_before_overlay": original_hashes.pop(Path("system.yaml")),
        }
        for index, (name, changes) in enumerate(
            sorted(scenarios.items()), start=int(include_reference)
        ):
            config = load_yaml(folder / "config.yaml")
            apply_scenario(folder, name, changes, config)
            write_yaml(output / "config" / f"{name}.yaml", config)
            tasks.append((name, parent, index))
        write_yaml(folder / "scenarios.yaml", scenarios)
        for name, checksum in original_hashes.items():
            if digest(folder / name) != checksum:
                raise ValueError(f"Unexpected modification to {parent}/{name}.")

    with (output / "cases.tsv").open("w") as stream:
        for name, parent, index in tasks:
            print(name, parent, index, sep="\t", file=stream)
    plugin_record = {}
    if plugin_wheel is not None:
        wheel_dir = output / "wheels"
        wheel_dir.mkdir()
        shutil.copyfile(plugin_wheel, wheel_dir / plugin_wheel.name)
        plugin_record = {
            "plugin_wheel": {
                "filename": plugin_wheel.name,
                "sha256": digest(plugin_wheel),
                "revision": plugin_revision,
            }
        }
    write_yaml(
        output / "provenance.yaml",
        {
            "parents": provenance,
            "sensitivity_plan_sha256": digest(plan_path),
            "preparation_script_sha256": digest(Path(__file__).resolve()),
            **plugin_record,
        },
    )
    shutil.copyfile(plan_path, output / PLAN.name)
    for filename in ("run.sbatch", "submit.sh", "euler.env.example"):
        shutil.copyfile(Path(__file__).with_name(filename), output / filename)
    with (output / "inputs.sha256").open("w") as stream:
        for path in sorted(output.rglob("*")):
            if path.is_file() and path != output / "inputs.sha256":
                print(digest(path), path.relative_to(output), sep="  ", file=stream)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--plan", type=Path, default=PLAN)
    parser.add_argument("--plugin-wheel", type=Path)
    parser.add_argument("--plugin-revision")
    args = parser.parse_args()
    prepare(args.output.resolve(), args.plan, args.plugin_wheel, args.plugin_revision)

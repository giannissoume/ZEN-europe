"""Check the declared combinations of the added CDR pathways."""

import pytest
import yaml
from zen_creator import DatasetCollection, Model
from zen_creator.utils.settings import ModelSet, Settings

from zen_europe.datasets.datasets.financial.ECB import ECBInflation
from zen_europe.elements.carriers import Olivine
from zen_europe.elements.conversion_technologies import SeawaterMineralization
from zen_europe.model_creator import DATA_PATH, ZenEuropeModel
from zen_europe.settings.basalt_erw import DELAYED_ERW_PLUGIN, DELAYED_INTENSITY_UNIT
from zen_europe.settings.structure import StructureSettings

LEGACY_DATA = DATA_PATH.parent / "tests" / "fixtures" / "legacy"

VARIANTS = {
    "baseline": (False, False, False, False),
    "bcr": (True, False, False, False),
    "erw_only": (False, True, False, False),
    "oae_only": (False, False, True, False),
    "bcr_erw": (True, True, False, False),
    "bcr_oae": (True, False, True, False),
    "erw_oae": (False, True, True, False),
    "bcr_erw_oae": (True, True, True, False),
    "electrochemical_oae_only": (False, False, False, True),
    "bcr_erw_oae_electrochemical": (True, True, True, True),
    "bcr_erw_oae_electrochemical_rollout": (True, True, True, True),
    "bcr_erw_oae_electrochemical_rollout_2034": (True, True, True, True),
    "bcr_erw_oae_electrochemical_rollout_2034_erw_delayed": (True, True, True, True),
    "bcr_erw_oae_electrochemical_rollout_2034_hydrogen_reference": (
        True,
        True,
        True,
        True,
    ),
    "bcr_erw_oae_electrochemical_rollout_2034_hydrogen_reference_erw_delayed": (
        True,
        True,
        True,
        True,
    ),
    "bcr_erw_oae_liming_delayed": (True, True, True, False),
}


def test_declared_cdr_variants_and_defaults():
    variants = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    assert variants.names == list(VARIANTS)
    assert "basalt_erw" not in StructureSettings().set_sectors
    assert "liming_oae" not in StructureSettings().set_sectors
    assert "electrochemical_oae" not in StructureSettings().set_sectors


@pytest.mark.parametrize("liming", [False, True])
def test_cement_owns_shared_limestone(liming):
    """Cement owns limestone; liming may consume it when cement is present."""
    config = LEGACY_DATA / "zen_europe_config.yaml"
    sectors = ["cement"]
    if liming:
        sectors = [*StructureSettings().set_sectors, "liming_oae"]
    settings = Settings.load_from_yaml(
        config, patch={"structure": {"set_sectors": sectors}}
    )
    model = Model.from_config(config, settings=settings)
    assert "cement_kiln" in model.conversion_technologies
    assert ("lime_production_ccs" in model.conversion_technologies) == liming
    assert list(model.carriers).count("limestone") == 1
    assert model.carriers["limestone"].price_import.default_value == 20


def test_liming_without_cement_fails_validation():
    """Liming requires cement; missing cement must not invent a supply sector."""
    config = LEGACY_DATA / "zen_europe_config.yaml"
    sectors = [s for s in StructureSettings().set_sectors if s != "cement"]
    sectors.append("liming_oae")
    settings = Settings.load_from_yaml(
        config, patch={"structure": {"set_sectors": sectors}}
    )
    with pytest.raises(ValueError, match="requires sector\\(s\\) \\['cement'\\]"):
        Model.from_config(config, settings=settings)


@pytest.mark.parametrize("name,enabled", VARIANTS.items())
def test_cdr_application_combination(name, enabled):
    variants = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    settings = Settings.load_from_yaml(
        LEGACY_DATA / "zen_europe_config.yaml", patch=variants.settings_patch(name)
    )
    model = Model.from_config(LEGACY_DATA / "zen_europe_config.yaml", settings=settings)
    bcr, erw, oae, electrochemical = enabled
    for technology, active in (
        ("biochar_application", bcr),
        ("basalt_application", erw),
        ("lime_ocean_application", oae),
        ("basalt_grinding", erw),
        ("lime_production_ccs", oae),
        ("lime_to_application", oae),
        ("seawater_mineralization", electrochemical),
    ):
        assert (technology in model.elements) == active, (name, technology)
    # Controls retain the common biomass/fuel pathway and baseline carbon system.
    for element in (
        "pyrolysis",
        "biochar",
        "biochar_to_hard_coal",
        "DAC",
        "carbon_storage",
    ):
        assert element in model.elements, (name, element)
    for carrier, active in (
        ("basalt", erw),
        ("ground_basalt", erw),
        ("limestone", True),  # every declared variant includes cement
        ("hydrated_lime", oae),
        ("hydrated_lime_for_application", oae),
        ("olivine", electrochemical),
    ):
        assert (carrier in model.carriers) == active, (name, carrier)
    assert sum(c.name == "diesel" for c in model.carriers.values()) == 1


def test_2034_comparison_preserves_baseline_and_electrochemical_rollout():
    config = LEGACY_DATA / "zen_europe_config.yaml"
    variants = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    parent_settings = Settings.load_from_yaml(
        config, patch=variants.settings_patch("bcr_erw_oae_electrochemical_rollout")
    )
    comparison_settings = Settings.load_from_yaml(
        config,
        patch=variants.settings_patch("bcr_erw_oae_electrochemical_rollout_2034"),
    )
    exclude = {"electrochemical_oae", "liming_oae"}
    assert parent_settings.model_dump(exclude=exclude) == (
        comparison_settings.model_dump(exclude=exclude)
    )
    parent = Model.from_config(config, settings=parent_settings)
    comparison = Model.from_config(config, settings=comparison_settings)
    assert parent.elements.keys() == comparison.elements.keys()
    early = parent.elements["seawater_mineralization"]
    late = comparison.elements["seawater_mineralization"]
    assert early.capacity_limit.df.loc[("DE", 2030)] == float("inf")
    assert late.capacity_limit.df.loc[("DE", 2030)] == 0
    assert late.capacity_limit.df.loc[("DE", 2034)] == float("inf")
    assert (
        late.max_diffusion_rate.default_value == early.max_diffusion_rate.default_value
    )
    assert late.capacity_addition_unbounded.default_value == (
        early.capacity_addition_unbounded.default_value
    )
    kiln = comparison.elements["lime_production_ccs"]
    assert kiln.max_diffusion_rate.default_value == pytest.approx(0.045)


def test_selected_combined_variant_delays_only_erw(tmp_path):
    config = LEGACY_DATA / "zen_europe_config.yaml"
    variants = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    parent = "bcr_erw_oae_electrochemical_rollout_2034_hydrogen_reference"
    models = []
    for name in (parent, parent + "_erw_delayed"):
        model = ZenEuropeModel.from_config(
            config,
            settings=Settings.load_from_yaml(
                config, patch=variants.settings_patch(name)
            ),
        )
        model.name = name
        model.output_folder = tmp_path
        model.write_config_file()
        models.append(model)
    immediate, delayed = models
    assert not immediate.config.plugins
    assert set(delayed.config.plugins) == {DELAYED_ERW_PLUGIN}
    paired = yaml.safe_load((delayed.output_path / "config.yaml").read_text())
    assert set(paired["plugins"]) == {DELAYED_ERW_PLUGIN}
    assert paired["analysis"]["dataset"] == "."
    assert immediate.elements.keys() == delayed.elements.keys()
    for model in models:
        assert isinstance(model.elements["olivine"], Olivine)
        sea = model.elements["seawater_mineralization"]
        assert isinstance(sea, SeawaterMineralization)
        assert sea.reference_carrier.default_value == ["hydrogen"]
        assert sea.capacity_addition_unbounded.default_value == 0
        assert sea.max_diffusion_rate.default_value == pytest.approx(0.13)
        kiln = model.elements["lime_production_ccs"]
        application = model.elements["lime_ocean_application"]
        assert kiln.reference_carrier.default_value == ["limestone"]
        assert kiln.capacity_addition_unbounded.default_value == 0
        assert kiln.max_diffusion_rate.default_value == pytest.approx(0.13)
        assert application.carbon_intensity_technology.default_value == pytest.approx(
            -0.8908906882591094
        )
    control = immediate.elements["basalt_application"].carbon_intensity_technology
    assert control.default_value == pytest.approx(-0.25138763078235477)
    basalt = delayed.elements["basalt_application"].carbon_intensity_technology
    assert basalt.default_value == 0
    assert basalt.unit == DELAYED_INTENSITY_UNIT


def test_sequential_variants_use_their_own_cdr_settings(monkeypatch):
    """Build two variants in one process while reusing the source collections."""
    monkeypatch.setattr(DatasetCollection, "_registries", {})
    config = LEGACY_DATA / "zen_europe_config.yaml"
    variants = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")

    def build(name, **overrides):
        patch = variants.settings_patch(name) | overrides
        settings = Settings.load_from_yaml(config, patch=patch)
        return ZenEuropeModel.from_config(config, settings=settings).elements

    base = build("bcr_erw_oae")
    bcr, erw, marine = (
        "biochar_application",
        "basalt_application",
        "lime_ocean_application",
    )
    plant = "lime_production_ccs"

    def inputs(elements, name):
        return {
            carrier: coefficient["default_value"]
            for entry in elements[name].conversion_factor.default_value
            for carrier, coefficient in entry.items()
        }

    # Materialize the first model's attributes before building the second.
    caps = {name: base[name].capacity_limit.df.loc["DE"] for name in (bcr, erw, marine)}
    flows = {name: inputs(base, name) for name in caps}
    prices = [
        (bcr, "opex_specific_variable"),
        (erw, "opex_specific_variable"),
        ("basalt", "price_import"),
        ("basalt_grinding", "capex_specific_conversion"),
        ("basalt_grinding", "opex_specific_fixed"),
        (plant, "capex_specific_conversion"),
        (plant, "opex_specific_fixed"),
        (plant, "opex_specific_variable"),
        ("limestone", "price_import"),
        (marine, "opex_specific_variable"),
    ]
    original = {
        (name, attr): getattr(base[name], attr).default_value for name, attr in prices
    }

    second = build(
        "bcr_erw_oae_liming_delayed",
        time={"price_year": 2024},
        biochar_cdr={
            "eligible_arable_fraction": 0.5,
            "deployment_period_years": 50,
            "delivery_km": 200,
        },
        basalt_erw={
            "eligible_arable_fraction": 0.5,
            "application_t_per_ha_year": 10,
            "delivery_km": 200,
        },
        liming_oae=variants.settings_patch("bcr_erw_oae_liming_delayed")["liming_oae"]
        | {
            "eligible_area_fraction": 0,
            "delivery_km": 200,
            "water_euro_per_m3": 12,
            "limestone_euro_per_t": 30,
            "utility_price_year": 2024,
            "cargo_t": 20000,
            "access_days": 2,
            "loading_days": 3,
            "slurry_kwh_per_t": 4,
            "generator_efficiency": 0.5,
        },
    )
    for name in (bcr, erw, marine):
        assert second[name].capacity_limit.df.loc["DE"] == pytest.approx(
            caps[name] * (0 if name == marine else 0.25)
        )
        assert inputs(second, name)["truck_mileage"] == pytest.approx(
            2 * flows[name]["truck_mileage"]
        )
        assert "200 km" in second[name].conversion_factor.sources[-1].description

    fuel_mwh_per_h = 1.408 * 11.63
    assert inputs(second, marine)["diesel"] == pytest.approx(
        (fuel_mwh_per_h / 30 + fuel_mwh_per_h * 24 * 2 / 20000 + 4 / 1000 / 0.5) / 1000
    )
    inflation = ECBInflation(base[plant].source_path).get_inflation_rate(2025, 2024)
    charter = (1 / (24 * 30) + 5 / 20000) / (1 / (24 * 30) + 2 / 40000)
    for name, attr in prices:
        factor = inflation
        if (name, attr) == (plant, "opex_specific_variable"):
            factor = 2
        elif name == "limestone":
            factor = 1.5
        elif name == marine:
            factor *= charter
        assert getattr(second[name], attr).default_value == pytest.approx(
            original[name, attr] * factor
        ), (name, attr)


@pytest.mark.parametrize(
    "override,capacity_factor",
    [
        ({}, 1),
        ({"eligible_arable_fraction": 0.5, "application_t_per_ha_year": 10}, 0.25),
    ],
)
def test_delayed_erw_changes_only_removal_and_writes_paired_config(
    tmp_path, override, capacity_factor
):
    from zen_creator import Dataset, DatasetCollection

    config = LEGACY_DATA / "zen_europe_config.yaml"
    variants = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    parent = "bcr_erw_oae_electrochemical_rollout_2034"
    delayed = parent + "_erw_delayed"

    def setup(name, overrides):
        Dataset._registries.clear()
        DatasetCollection._registries.clear()
        patch = variants.settings_patch(name)
        patch["basalt_erw"] = patch.get("basalt_erw", {}) | overrides
        settings = Settings.load_from_yaml(config, patch=patch)
        model = ZenEuropeModel.from_config(config, settings=settings)
        model.name = name
        model.output_folder = tmp_path
        model.output_path.mkdir(exist_ok=True)
        model.write_config_file()
        return model

    base = setup(parent, {})
    default_limit = base.elements["basalt_application"].capacity_limit.df
    comparison = setup(delayed, override)
    control = setup(parent, override)
    assert comparison.elements.keys() == control.elements.keys()
    assert comparison.settings.model_dump(exclude={"basalt_erw"}) == (
        control.settings.model_dump(exclude={"basalt_erw"})
    )
    before = control.elements["basalt_application"]
    after = comparison.elements["basalt_application"]
    assert before.capacity_limit.df.equals(after.capacity_limit.df)
    assert after.capacity_limit.df.loc["DE"] == pytest.approx(
        default_limit.loc["DE"] * capacity_factor
    )
    assert (
        before.conversion_factor.default_value == after.conversion_factor.default_value
    )
    assert (
        before.opex_specific_variable.default_value
        == after.opex_specific_variable.default_value
    )
    assert before.carbon_intensity_technology.default_value == pytest.approx(
        -0.25138763078235477
    )
    assert after.carbon_intensity_technology.default_value == 0
    assert after.carbon_intensity_technology.unit == DELAYED_INTENSITY_UNIT
    normal_config = yaml.safe_load((tmp_path / "config.yaml").read_text())
    paired_config = yaml.safe_load((comparison.output_path / "config.yaml").read_text())
    assert "plugins" not in normal_config
    assert paired_config["analysis"]["dataset"] == "."
    assert paired_config["plugins"][DELAYED_ERW_PLUGIN] == {
        "removal_potential": 0.25138763078235477,
        "annual_fraction": 0.05690366736301161,
    }


def test_liming_delay_preserves_control_and_serializes_source_weights():
    config = LEGACY_DATA / "zen_europe_config.yaml"
    variants = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")

    def variant(name):
        settings = Settings.load_from_yaml(config, patch=variants.settings_patch(name))
        return Model.from_config(config, settings=settings)

    control = variant("bcr_erw_oae")
    delayed = variant("bcr_erw_oae_liming_delayed")
    assert control.elements.keys() == delayed.elements.keys()
    assert not control.config.plugins
    assert not delayed.settings.basalt_erw.use_delayed_removal
    assert delayed.settings.liming_oae.first_available_year is None
    assert delayed.settings.liming_oae.rollout_kilns_per_four_years is None
    assert control.settings.model_dump() == delayed.settings.model_dump() | {
        "liming_oae": delayed.settings.liming_oae.model_dump()
        | {
            "use_delayed_uptake": False,
        }
    }
    before = control.elements["lime_ocean_application"]
    after = delayed.elements["lime_ocean_application"]
    assert before.capacity_limit.df.equals(after.capacity_limit.df)
    assert before.carbon_intensity_technology.default_value == -0.8908906882591094
    assert after.carbon_intensity_technology.default_value == 0
    assert (
        after.carbon_intensity_technology.unit
        == "zen_europe_liming_plugin_required/tproduct"
    )
    timing = delayed.config.plugins["zen_europe_liming_timing"]
    shares = timing["annual_shares"]
    assert len(shares) == 16 and sum(shares) == pytest.approx(1)
    assert shares[:4] == pytest.approx(
        [0.4826725231, 0.2421516603, 0.0897989156, 0.0539810356]
    )
    assert timing["gross_uptake_tco2_per_t"] * shares[0] == pytest.approx(0.43000845635)


def test_delayed_dataset_preserves_generation_config_inside_output(tmp_path):
    output = tmp_path / "delayed"
    output.mkdir()
    config = output / "config.yaml"
    data = yaml.safe_load((LEGACY_DATA / "zen_europe_config.yaml").read_text())
    data["source_path"] = str(DATA_PATH / "raw_data")
    original = yaml.safe_dump(data)
    config.write_text(original)
    variants = ModelSet.load_from_yaml(LEGACY_DATA / "models.yaml")
    patch = variants.settings_patch(
        "bcr_erw_oae_electrochemical_rollout_2034_erw_delayed"
    )
    settings = Settings.load_from_yaml(config, patch=patch)
    model = ZenEuropeModel.from_config(config, settings=settings)
    model.name = output.name
    model.output_folder = output.parent

    for write in (model.write, model.write_config_file):
        with pytest.raises(
            ValueError, match="would replace its generation configuration"
        ):
            write()
        assert config.read_text() == original

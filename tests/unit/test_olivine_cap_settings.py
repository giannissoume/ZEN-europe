"""Verify that the generated solver configuration carries only enabled caps."""

import pytest
import yaml

from zen_europe.model_creator import DATA_PATH, ZenEuropeModel
from zen_europe.settings.electrochemical_oae import OLIVINE_CAP_PLUGIN


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({}, None),
        ({"use_olivine_cap": True}, 8.4e6),
        ({"use_olivine_cap": True, "olivine_cap_mt_per_year": 30}, 30e6),
        ({"use_olivine_cap": True, "olivine_cap_mt_per_year": 60}, 60e6),
    ],
)
def test_generated_olivine_cap_config(tmp_path, settings, expected):
    """Exercise the same settings application and config writer as ZEN-Europe."""
    config = tmp_path / "generation.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "source_path": str(DATA_PATH / "raw_data"),
                "settings": {
                    "region": {"set_nodes": ["DE", "FR"]},
                    "structure": {"energy_system": "", "set_sectors": []},
                    "electrochemical_oae": settings,
                },
            }
        )
    )
    model = ZenEuropeModel.from_config(config)
    model.name = "s5"
    model.output_folder = tmp_path / "output"
    model.write_config_file()
    path = model.output_path if expected is not None else model.output_folder
    exported = yaml.safe_load((path / "config.yaml").read_text())
    cap = exported.get("plugins", {}).get(OLIVINE_CAP_PLUGIN)
    if expected is None:
        assert cap is None
    else:
        assert cap["cap_t_per_year"] == expected
        if expected == 8.4e6:
            assert cap["source_doi"] == "10.1088/1748-9326/ad4efb"
        else:
            assert cap["basis"] == "scenario_override"

"""Unit tests for the existing capacity of pyrolysis."""

from __future__ import annotations

import pandas as pd
import pytest
from zen_creator import Attribute, Model

from zen_europe.datasets.datasets.technology.biochar_market_report import (
    BiocharMarketReport,
)
from zen_europe.elements.conversion_technologies.pyrolysis import Pyrolysis

# DEA: 0.45 MWh biochar (hard coal) per 0.19 MWh oil
BIOCHAR_PER_OIL = 0.45 / 0.19


def test_capacity_is_biochar_capacity_per_oil_output(
    model: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Exercise the upstream reference through the normal lazy capacity setter.
    monkeypatch.setattr(
        Pyrolysis,
        "_set_reference_carrier",
        lambda self: Attribute(
            "reference_carrier", element=self, default_value=["oil"]
        ),
    )
    element = Pyrolysis(model=model)
    attr = element.capacity_existing
    biochar = BiocharMarketReport(model.source_path).calculate_capacity_addition(
        element
    )
    assert attr.df is not None
    assert attr.df.to_numpy().sum() == pytest.approx(
        biochar.to_numpy().sum() / BIOCHAR_PER_OIL
    )


def test_project_capacity_is_gw_of_biochar_by_node_and_vintage(model: Model) -> None:
    element = Pyrolysis(model=model)
    assert element.reference_carrier.default_value == ["biochar"]
    additions = BiocharMarketReport(model.source_path).calculate_capacity_addition(
        element
    )
    expected = additions.stack().rename_axis(["node", "year_construction"])
    assert isinstance(expected, pd.Series)
    attr = element.capacity_existing
    assert attr.unit == "GW"
    assert isinstance(attr.df, pd.Series) and attr.df.sum() > 0
    pd.testing.assert_series_equal(
        attr.df.sort_index(),
        expected[expected > 0].rename("capacity_existing").sort_index(),
    )

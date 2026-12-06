"""Calendar-year timing of gross ocean-liming uptake from the C-Worthy Atlas."""

from math import isclose
from pathlib import Path

import numpy as np
import pandas as pd
from zen_creator import Dataset, MetaData


class CWorthyLimingTiming(Dataset[pd.Series]):
    """Equal regional weighting of the three adopted Atlas timing curves."""

    name = "cworthy_liming_timing"

    def _set_metadata(self) -> MetaData:
        return MetaData(
            name=self.name,
            title="Ocean Carbon Dioxide Removal Atlas: Global OAE Efficiency Map",
            author=["C-Worthy", "Mengyang Zhou", "Michael D. Tyka", "and co-authors"],
            publication="Nature Climate Change",
            publication_year=2025,
            doi="10.1038/s41558-024-02179-9",
            url="https://source.coop/cworthy/oae-efficiency-atlas/README.md",
            note=(
                "ODC-By 1.0. Equal average of North Sea shelf, northern and western "
                "Atlantic, and Biscay and Atlantic Iberia shares. Each region already "
                "averages January, April, July and October releases after normalizing "
                "each seasonal curve to month 180. A late-season release can have "
                "uptake in calendar offset 15. Use this one timing curve at all "
                "eligible nodes, including the Mediterranean, Baltic and Black Sea "
                "coverage gaps. Month 180 is a diagnostic endpoint. The Atlas "
                "shares time the existing gross coefficient."
            ),
        )

    def _set_path(self) -> Path:
        if self.source_path is None:
            raise ValueError(
                "source_path is required for the Atlas liming timing curve."
            )
        return (
            Path(self.source_path)
            / "03-technology/oae_liming/cworthy_liming_timing.csv"
        )

    def _set_data(self) -> pd.Series:
        shares = pd.read_csv(
            self.path, index_col="calendar_year_offset", float_precision="round_trip"
        )["share"]
        if (
            list(shares.index) != list(range(16))
            or not np.isfinite(shares).all()
            or not isclose(shares.sum(), 1, rel_tol=0, abs_tol=1e-12)
        ):
            raise ValueError(
                "Atlas timing shares must cover offsets 0–15 and sum to one."
            )
        return shares

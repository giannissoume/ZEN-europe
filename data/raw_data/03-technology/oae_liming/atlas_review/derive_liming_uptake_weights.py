"""Average the three Atlas review curves without further normalization."""

import argparse
import csv
from math import isclose, isfinite
from pathlib import Path
from statistics import fmean

GROUPS = (
    "North Sea shelf",
    "Northern and western Atlantic",
    "Biscay and Atlantic Iberia",
)
OFFSETS = range(16)
REVIEW = Path(__file__).resolve().parent


def read_shares(source: Path) -> list[float]:
    """Read each regional offset once and return the equal-weight mean."""
    curves: dict[str, dict[int, float]] = {group: {} for group in GROUPS}
    with source.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            curve = curves[row["group"]]
            offset = int(row["calendar_year_offset"])
            share = float(row["candidate_share"])
            if offset in curve or not isfinite(share):
                raise ValueError(
                    f"Invalid or duplicate share for {row['group']}, {offset}."
                )
            curve[offset] = share
    for curve in curves.values():
        if set(curve) != set(OFFSETS) or not isclose(fmean(curve.values()) * 16, 1):
            raise ValueError("Each Atlas curve must cover offsets 0–15 and sum to one.")
    return [fmean(curves[group][offset] for group in GROUPS) for offset in OFFSETS]


def main() -> None:
    """Write model-ready calendar-year shares."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input",
        default=REVIEW / "cworthy_atlas_region_shares.csv",
        nargs="?",
        type=Path,
    )
    parser.add_argument(
        "output",
        default=REVIEW.parent / "cworthy_liming_timing.csv",
        nargs="?",
        type=Path,
    )
    args = parser.parse_args()
    weights = read_shares(args.input)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("calendar_year_offset", "share"))
        writer.writerows(enumerate(weights))


if __name__ == "__main__":
    main()

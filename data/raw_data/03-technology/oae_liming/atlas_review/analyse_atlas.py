"""Produce the C-Worthy liming timing review from the three published NetCDFs."""

import argparse
import csv
import hashlib
import json
from calendar import monthrange
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import xarray as xr
from cftime import num2date

BASE = "https://data.source.coop/cworthy/oae-efficiency-atlas/"
INPUTS = {
    "oae_eff_curves_global.nc": "data/oae_eff_curves_global.nc",
    "polygon_masks.nc": "data/polygon_masks.nc",
    "polygon-000-release.nc": (
        "data/experiments/000/01/alk-forcing.000-1999-01.pop.h.0347-01.nc"
    ),
}
# (Label, target longitude, target latitude, expected polygon at nearest wet cell)
SITES = [
    ("Southern North Sea", 4, 55, 16),
    ("Skagerrak", 9, 58.5, 62),
    ("Norwegian Sea", 5, 67, 99),
    ("West of Ireland", -11, 53, 49),
    ("Celtic Sea", -8, 49, 44),
    ("English Channel", -2, 50, 25),
    ("Bay of Biscay", -5, 45, 98),
    ("Portuguese shelf", -10, 40, 11),
    ("Gulf of Cádiz", -8, 36, 34),
]
COVERAGE = [
    ("Baltic Proper", 19, 57, 0),
    ("Gulf of Bothnia", 20, 62, 0),
    ("Alboran Sea", -3, 36, 0),
    ("Balearic Sea", 3, 40, 0),
    ("Gulf of Lion", 5, 42, 0),
    ("Tyrrhenian Sea", 12, 40, 0),
    ("Adriatic Sea", 17, 43, 0),
    ("Ionian Sea", 19, 37, 0),
    ("Aegean Sea", 25, 38, 0),
    ("Black Sea", 30, 44, 0),
]
GROUPS = {
    "North Sea shelf": (16, 62),
    "Northern and western Atlantic": (99, 49, 44, 25),
    "Biscay and Atlantic Iberia": (98, 11, 34),
}
SEASONS = {"January": 1, "April": 4, "July": 7, "October": 10}
COLORS = ("#1464a5", "#087f73", "#bd5526", "#964878")
GROSS_TCO2_PER_T = 0.8908906882591094


def nearest_wet_cell(longitudes, latitudes, wet, longitude, latitude):
    """Locate the nearest wet cell by great-circle distance."""
    radians = np.deg2rad
    phi, phi0 = radians(latitudes), radians(latitude)
    separation = radians(longitudes - longitude)
    cosangle = np.sin(phi) * np.sin(phi0) + np.cos(phi) * np.cos(phi0) * np.cos(
        separation
    )
    ij = np.unravel_index(np.argmax(np.where(wet, cosangle, -np.inf)), wet.shape)
    return ij, float(6371 * np.arccos(np.clip(cosangle[ij], -1, 1)))


def curve_metrics(atlas, polygon, season, month):
    """Report observed timing normalized separately to each season's month 180."""
    selection = atlas.sel(region="Atlantic", polygon=polygon, season=season)
    valid = np.isfinite(selection.OAE_efficiency.values)
    cumulative = selection.OAE_efficiency.values[valid]
    midpoints = selection.time.values[valid]
    widths = selection.time_delta.values[valid]
    assert len(cumulative) == 180
    start, end = midpoints - widths / 2, midpoints + widths / 2
    assert np.array_equal(start[1:], end[:-1])
    dates = num2date(midpoints, atlas.time.attrs["units"], atlas.time.attrs["calendar"])
    assert (dates[0].year, dates[0].month) == (347, month)
    expected_widths = [monthrange(2001, t.month)[1] for t in dates]
    assert np.array_equal(widths, expected_widths)
    assert end[-1] - start[0] == 15 * 365
    # Each flux increment belongs to its integration month, including December.
    calendar_offsets = np.array([t.year - dates[0].year for t in dates])
    increments = np.diff(cumulative, prepend=0)
    end_efficiency = float(cumulative[-1])
    annual = np.bincount(calendar_offsets, weights=increments, minlength=16)
    shares = annual / end_efficiency
    assert np.isclose(shares.sum(), 1)
    last_five = (cumulative[-1] - cumulative[119]) / end_efficiency
    # Illustrative only: five more years at the mean rate in elapsed years 11–15,
    # when positive. This is a scale check, never a source of adopted weights.
    extension = max(0.0, last_five)
    return {
        "cumulative": cumulative,
        "shares": shares,
        "efficiency_y15": end_efficiency,
        "gain_y11_to_y15": float(last_five),
        "gain_y15": float((cumulative[-1] - cumulative[167]) / end_efficiency),
        "app_share_with_tail_sensitivity": float(shares[0] / (1 + extension)),
        "reference_share_after_y15_sensitivity": extension / (1 + extension),
    }


def write_csv(path, records):
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)


def plot_curves(seasonal, output):
    fig, axes = plt.subplots(3, 3, figsize=(12, 8.8), sharex=True, sharey=True)
    fig.subplots_adjust(
        left=0.09, right=0.98, top=0.82, bottom=0.134, wspace=0.16, hspace=0.33
    )
    years = np.arange(181) / 12
    for (name, _, _, polygon), ax in zip(SITES, axes.flat, strict=True):
        for (season, _), color in zip(SEASONS.items(), COLORS, strict=True):
            raw = seasonal[name][season]["cumulative"]
            ax.plot(years, np.r_[0, raw], color=color, lw=1.5, label=season)
        ax.set_title(
            f"{name}  ·  {polygon:03d}", loc="left", fontsize=10.7, weight="bold"
        )
        ax.axvline(4, color="#526175", lw=0.75, ls="--", alpha=0.55)
        ax.axvspan(10, 15, color="#e9edf3", zorder=-2, alpha=0.7)
        ax.set(
            xlim=(0, 15),
            ylim=(0, 0.9),
            xticks=[0, 4, 8, 12, 15],
            yticks=[0, 0.3, 0.6, 0.9],
        )
        ax.grid(axis="y", linewidth=0.55, alpha=0.32)
        ax.spines[["right", "top"]].set_visible(False)
        ax.tick_params(labelsize=9)
    fig.text(
        0.09,
        0.945,
        "Ocean CO₂ uptake varies with release location and season",
        fontsize=18,
        weight="bold",
        color="#182535",
    )
    fig.text(
        0.09,
        0.906,
        "C-Worthy Atlas · Nine near-coastal Northeast Atlantic release polygons",
        fontsize=11,
        color="#48566a",
    )
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        ncol=4,
        loc="upper right",
        bbox_to_anchor=(0.98, 0.90),
        frameon=False,
        fontsize=10,
    )
    fig.supylabel(
        "Cumulative additional uptake (mol CO₂ per mol alkalinity)",
        x=0.023,
        y=0.49,
        fontsize=11,
    )
    fig.supxlabel("Elapsed years since release", y=0.077, fontsize=11)
    fig.text(
        0.09,
        0.034,
        "Shading marks elapsed years 10–15. Dashed lines mark four elapsed years. "
        "Calendar-year shares are reported separately.",
        fontsize=9,
        color="#48566a",
    )
    fig.savefig(output / "atlas_uptake.png", dpi=180)
    plt.close(fig)


def plot_coverage(lon, lat, wet, covered, points, output):
    fig, ax = plt.subplots(figsize=(10, 8.0))
    fig.subplots_adjust(left=0.09, right=0.97, top=0.85, bottom=0.16)
    window = (lon >= -25) & (lon <= 42) & (lat >= 31) & (lat <= 75)
    ax.scatter(
        lon[window & ~wet], lat[window & ~wet], s=4, c="#dfe2e6", lw=0, label="Land"
    )
    ax.scatter(
        lon[window & covered],
        lat[window & covered],
        s=8,
        c="#6699b9",
        lw=0,
        label="Water cell in release mask",
    )
    gaps = window & wet & ~covered
    ax.scatter(
        lon[gaps],
        lat[gaps],
        s=8,
        c="#dc8c55",
        lw=0,
        label="Water cell outside release mask",
    )
    for record in points:
        x, y = record["grid_longitude"], record["grid_latitude"]
        if record["covered"]:
            ax.scatter(
                x, y, s=24, c="#082e4d", edgecolors="white", linewidth=0.6, zorder=3
            )
            ax.annotate(
                f"{record['mask_id']:03d}",
                (x, y),
                xytext=(5, 5),
                textcoords="offset points",
                fontsize=8,
                weight="bold",
                color="#082e4d",
            )
        else:
            ax.scatter(x, y, s=22, fc="none", ec="#893a13", linewidth=0.9, zorder=3)
    ax.set(
        xlim=(-25, 42), ylim=(31, 75), xlabel="Longitude (°E)", ylabel="Latitude (°N)"
    )
    ax.grid(lw=0.5, alpha=0.27)
    ax.legend(loc="upper right", frameon=True, fontsize=9)
    fig.text(
        0.09,
        0.94,
        "Atlas release coverage around Europe",
        fontsize=18,
        weight="bold",
        color="#182535",
    )
    fig.text(
        0.09,
        0.899,
        "CESM wet cells, release masks and selected diagnostic sites",
        fontsize=11,
        color="#48566a",
    )
    fig.text(
        0.09,
        0.066,
        "Numbers mark sampled Atlantic polygons. Rings mark basin coverage checks.",
        fontsize=9,
        color="#48566a",
    )
    fig.savefig(output / "atlas_coverage.png", dpi=170)
    plt.close(fig)


def process(inputs, output):
    """Read the published files, check coverage, and calculate review diagnostics."""
    with (
        xr.open_dataset(
            inputs / "oae_eff_curves_global.nc", decode_times=False
        ) as atlas,
        xr.open_dataset(inputs / "polygon_masks.nc") as masks,
        xr.open_dataset(inputs / "polygon-000-release.nc", decode_times=False) as grid,
    ):
        assert atlas.sizes == {"region": 4, "season": 4, "polygon": 300, "time": 189}
        assert atlas.time.attrs == {
            "units": "days since 0000-01-01",
            "calendar": "noleap",
        }
        assert list(atlas.season.values) == list(SEASONS)
        counts = atlas.OAE_efficiency.notnull().sum("time")
        assert int((counts == 180).sum()) == 2758
        assert int((counts.sel(region="Atlantic") == 180).sum()) == 600
        polygon_id = masks.polygon_id.values
        lon = (grid.TLONG.values + 180) % 360 - 180
        lat = grid.TLAT.values
        wet = grid.KMT.values > 0
        real_zero = (grid.ALK_FLUX.values.squeeze() > 0) & wet
        assert real_zero.sum() == 61 and np.all(polygon_id[real_zero] == 0)
        assert np.all(lon[real_zero] < -47) and np.all(lat[real_zero] > 57)
        assert (grid.time_bound.values.squeeze() == [126655, 126686]).all()
        assert float(atlas.time.values[0]) == grid.time_bound.values.mean()
        covered = wet & ((polygon_id != 0) | real_zero)
        points = []
        for name, x, y, expected in SITES + COVERAGE:
            ij, distance = nearest_wet_cell(lon, lat, wet, x, y)
            assert polygon_id[ij] == expected and bool(covered[ij]) == bool(expected)
            points.append(
                {
                    "site": name,
                    "target_longitude": x,
                    "target_latitude": y,
                    "grid_longitude": float(lon[ij]),
                    "grid_latitude": float(lat[ij]),
                    "distance_km": distance,
                    "mask_id": int(polygon_id[ij]),
                    "covered": bool(covered[ij]),
                }
            )
        write_csv(output / "atlas_coverage.csv", points)
        plot_coverage(lon, lat, wet, covered, points, output)
        seasonal = {
            name: {
                season: curve_metrics(atlas, polygon, season, month)
                for season, month in SEASONS.items()
            }
            for name, _, _, polygon in SITES
        }

    summary = []
    shares = []
    for name, _, _, polygon in SITES:
        data = seasonal[name]
        stats = dict(data)
        stats["Equal-season mean"] = {
            key: np.mean([x[key] for x in data.values()], axis=0)
            for key in data["January"]
            if key != "cumulative"
        }
        for season, values in stats.items():
            annual = values["shares"]
            summary.append(
                {
                    "site": name,
                    "atlantic_polygon": polygon,
                    "release_season": season,
                    "application_year_pct_of_y15": 100 * annual[0],
                    "first_four_calendar_years_pct_of_y15": 100 * annual[:4].sum(),
                    "through_application_year_plus_four_pct_of_y15": 100
                    * annual[:5].sum(),
                    "y15_mol_co2_per_mol_alkalinity": values["efficiency_y15"],
                    "gain_in_elapsed_years_11_to_15_pct_of_y15": 100
                    * values["gain_y11_to_y15"],
                    "gain_in_elapsed_year_15_pct_of_y15": 100 * values["gain_y15"],
                    "app_year_tco2_per_t_using_y15": GROSS_TCO2_PER_T * annual[0],
                    "app_year_pct_with_tail_sensitivity": 100
                    * values["app_share_with_tail_sensitivity"],
                    "pct_after_y15_with_tail_sensitivity": 100
                    * values["reference_share_after_y15_sensitivity"],
                    "negative_calendar_increments": int((annual < 0).sum()),
                    "minimum_calendar_share_pct": 100 * np.min(annual),
                }
            )
            for year, fraction in enumerate(annual):
                shares.append(
                    {
                        "site": name,
                        "atlantic_polygon": polygon,
                        "release_season": season,
                        "calendar_year_offset": year,
                        "share_of_month_180_reference": fraction,
                    }
                )
    write_csv(output / "atlas_summary.csv", summary)
    write_csv(output / "atlas_candidate_shares.csv", shares)
    groups = []
    for group, polygons in GROUPS.items():
        group_shares = np.array(
            [
                [
                    r["share_of_month_180_reference"]
                    for r in shares
                    if r["release_season"] == "Equal-season mean"
                    and r["atlantic_polygon"] == polygon
                ]
                for polygon in polygons
            ]
        ).mean(axis=0)
        assert np.isclose(group_shares.sum(), 1)
        groups.extend(
            {
                "group": group,
                "calendar_year_offset": offset,
                "candidate_share": fraction,
            }
            for offset, fraction in enumerate(group_shares)
        )
    write_csv(output / "atlas_candidate_groups.csv", groups)
    plot_curves(seasonal, output)


def main():
    """Run the review and attach hashes to identify the exact downloaded files."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_directory", type=Path)
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    args.output_directory.mkdir(parents=True, exist_ok=True)
    process(args.input_directory, args.output_directory)
    records = {}
    for name, path in INPUTS.items():
        with (args.input_directory / name).open("rb") as source:
            records[name] = {
                "source": BASE + path,
                "sha256": hashlib.file_digest(source, "sha256").hexdigest(),
            }
    provenance = {
        "source": "[C]Worthy Ocean Carbon Dioxide Removal Atlas",
        "documentation": "https://source.coop/cworthy/oae-efficiency-atlas/README.md",
        "licence": "Open Data Commons Attribution License (ODC-By) v1.0",
        "licence_url": BASE + "LICENSE.txt",
        "citation": "https://doi.org/10.1038/s41558-024-02179-9",
        "polygon_index_reference": (
            "https://github.com/CWorthy-ocean/OAE-Efficiency-Map-v0/blob/"
            "c4ca920dcf406df7cb44aa87e35ec0e1f648f380/analysis/Polygons.ipynb"
        ),
        "files": records,
        "coverage": (
            "2,758 complete 180-month curves of 2,760 documented experiments. "
            "South 097 July and Southern_Ocean 001 January are missing in this file. "
            "All 600 Atlantic season/polygon combinations are present."
        ),
        "units": "Cumulative additional mol CO2 per mol alkalinity added",
        "method": (
            "Difference the cumulative values at the 180 monthly intervals. "
            "Use no-leap month midpoints to assign increments to calendar years. "
            "Check month bounds with time_delta. "
            "Normalize each season to month 180 and average four equally. "
            "Keep signed increments. These are candidate weights for review."
        ),
    }
    (args.output_directory / "atlas_provenance.json").write_text(
        json.dumps(provenance, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()

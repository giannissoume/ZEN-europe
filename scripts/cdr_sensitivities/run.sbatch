#!/usr/bin/env bash
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem-per-cpu=20G
#SBATCH --time=24:00:00
#SBATCH --output=%x-%A_%a.out
#SBATCH --error=%x-%A_%a.err

set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
module load stack/2025-06 gcc/12.2.0 python/3.13.0 gurobi/13.0.0
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
unset PYTHONPATH PYTHONHOME
export PYTHONNOUSERSITE=1

line=$((SLURM_ARRAY_TASK_ID + 1))
IFS=$'\t' read -r case_id parent scenario_index < <(sed -n "${line}p" cases.tsv)
dataset="$PWD/inputs/$parent"
result="$PWD/results/$case_id/$SLURM_JOB_ID"
mkdir -p "$result"
mkdir -p "$result/tmp"
export TMPDIR="$result/tmp"
cp "config/$case_id.yaml" "$result/config.yaml"
printf '%s\t%s\t%s\n' "$case_id" "$parent" "$scenario_index" > "$result/case.tsv"
solver/bin/python -m zen_garden --config "$result/config.yaml" --dataset "$dataset" \
  --job_index "$scenario_index" --folder_output "$result/output"

solver/bin/python - "$case_id" "$parent" "$result/output/$parent/scenario_$case_id" "$result/config.yaml" <<'PY'
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr
import yaml

case, parent, directory, config_path = sys.argv[1:]
directory = Path(directory)
cap_config = yaml.safe_load(Path(config_path).read_text()).get("plugins", {})
cap = cap_config.get("zen_europe_olivine_cap")
plugins = ["basalt_removal_annual"] if parent in ("S3", "S4", "S5") else []
if parent in ("S4", "S5"):
    plugins.append("liming_oae_uptake_annual")
for kind in ("variables", "parameters", "duals"):
    with xr.open_dataset(directory / f"{kind}.nc") as data:
        if not data.data_vars:
            raise ValueError(f"Empty {kind} result for {case}")
        if kind in ("variables", "duals"):
            for name in plugins:
                key = f"constraint_{name}" if kind == "duals" else name
                array = data[key].load()
                if array.dims != ("set_years",) or array.size != 13 or not np.isfinite(array).all():
                    raise ValueError(f"Unexpected {key} in {case}")
        if kind == "duals":
            key = "constraint_olivine_use_annual"
            if cap is not None:
                cap_duals = data[key].load()
                if cap_duals.dims != ("set_years",) or cap_duals.size != 13 or np.isinf(cap_duals).any():
                    raise ValueError(f"Unexpected {key} in {case}")
            elif key in data:
                raise ValueError(f"Unexpected olivine cap in {case}")
if cap is not None:
    (time_file,) = directory.glob("dict_all_sequence_time_steps*.json")
    periods = json.loads(time_file.read_text())["time_steps_year2operation"]
    tech = "seawater_mineralization"
    units = pd.read_hdf(directory / "variables_units.h5", key="flow_conversion_input")
    if units.loc[tech, "olivine"] != "kilotproduct / hour":
        raise ValueError(f"Unexpected olivine input unit in {case}")
    with (xr.open_dataset(directory / "variables.nc") as variables,
          xr.open_dataset(directory / "parameters.nc") as parameters):
        flow = variables.flow_conversion_input.sel(
            set_conversion_technologies=tech, set_input_carriers="olivine"
        )
        power = {"set_technologies": tech, "set_capacity_types": "power"}
        capacity_limit = parameters.capacity_limit.sel(power)
        capacity = variables.capacity.sel(power)
        unavailable = (
            (capacity_limit.max("set_location") == 0)
            & (capacity.fillna(0) == 0).all("set_location")
        )
        cap_duals, unavailable = xr.align(cap_duals, unavailable, join="exact")
        steps_by_year = [periods[str(year)] for year in cap_duals.set_years.values]
        tonnes = np.array([
            1000 * (flow.sel(set_time_steps_operation=steps)
                    * parameters.time_steps_operation_duration.sel(set_time_steps_operation=steps))
            .sum().item()
            for steps in steps_by_year
        ])
    limit = cap["cap_t_per_year"]
    if len(periods) != 13 or not np.isfinite(tonnes).all() or max(tonnes) > limit + 1:
        raise ValueError(f"Unexpected annual olivine consumption in {case}: {tonnes}")
    # The LP omits cap rows for years with no operating variables.
    allowed_missing = unavailable.values & (np.abs(tonnes) <= 1)
    if (np.isnan(cap_duals.values) & ~allowed_missing).any():
        raise ValueError(f"Missing olivine cap dual in a year with available capacity or use in {case}")
    print(f"{case}: maximum annual olivine consumption {max(tonnes):.3f} t, cap {limit:g} t")
print(f"{case}: verified result exports")
PY

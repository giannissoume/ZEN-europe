#!/usr/bin/env bash
#SBATCH --account=es_rre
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
unset PYTHONPATH
export PYTHONNOUSERSITE=1

line=$((SLURM_ARRAY_TASK_ID + 1))
IFS=$'\t' read -r case_id parent scenario_index < <(sed -n "${line}p" cases.tsv)
dataset="$PWD/inputs/$parent"
result="$PWD/results/$case_id/$SLURM_JOB_ID"
mkdir -p "$result"
cp "config/$case_id.yaml" "$result/config.yaml"
printf '%s\t%s\t%s\n' "$case_id" "$parent" "$scenario_index" > "$result/case.tsv"
solver/bin/python -m zen_garden --config "$result/config.yaml" --dataset "$dataset" \
  --job_index "$scenario_index" --folder_output "$result/output"

solver/bin/python - "$case_id" "$parent" "$result/output/$parent/scenario_$case_id" <<'PY'
import sys
from pathlib import Path

import numpy as np
import xarray as xr

case, parent, directory = sys.argv[1:]
plugins = ["basalt_removal_annual"] if parent in ("S3", "S4", "S5") else []
if parent in ("S4", "S5"):
    plugins.append("liming_oae_uptake_annual")
for kind in ("variables", "parameters", "duals"):
    with xr.open_dataset(Path(directory) / f"{kind}.nc") as data:
        if not data.data_vars:
            raise ValueError(f"Empty {kind} result for {case}")
        if kind in ("variables", "duals"):
            for name in plugins:
                key = f"constraint_{name}" if kind == "duals" else name
                array = data[key].load()
                if array.dims != ("set_years",) or array.size != 13 or not np.isfinite(array).all():
                    raise ValueError(f"Unexpected {key} in {case}")
print(f"{case}: verified result exports")
PY

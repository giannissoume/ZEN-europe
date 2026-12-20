#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

mode=${1:-submit}
case "$mode" in
  preflight|launch|submit) ;;
  *) printf 'Usage: bash submit.sh [preflight|launch|submit]\n' >&2; exit 2 ;;
esac

if [[ -f euler.env ]]; then
  source ./euler.env
fi
: "${EULER_TARGET:?Set EULER_TARGET in euler.env or your shell}"
: "${EULER_ACCOUNT:?Set EULER_ACCOUNT in euler.env or your shell}"
: "${EULER_SOLVER_BATCH:?Set EULER_SOLVER_BATCH in euler.env or your shell}"
if [[ ! "$EULER_TARGET" =~ ^[[:alnum:]][[:alnum:]_.-]*@[[:alnum:]][[:alnum:].-]*$ ||
      ! "$EULER_ACCOUNT" =~ ^[[:alnum:]][[:alnum:]_.-]*$ ||
      ! "$EULER_SOLVER_BATCH" =~ ^[[:alnum:]][[:alnum:]_.-]*$ ]]; then
  printf 'Invalid Euler target, account or solver batch. See euler.env.example.\n' >&2
  exit 2
fi
shasum -a 256 -c inputs.sha256 --quiet
if [[ "$mode" == launch ]]; then
  remote_batch=$(cat latest-euler-batch.txt)
else
  stage=$(mktemp -d)
  trap 'rm -rf "$stage"' EXIT
  archive="$stage/inputs.tar.gz"
  files=(inputs config cases.tsv provenance.yaml cdr_sensitivities.yaml run.sbatch
         inputs.sha256 submit.sh euler.env.example)
  if [[ -d wheels ]]; then
    files+=(wheels)
  fi
  COPYFILE_DISABLE=1 tar -czf "$archive" "${files[@]}"
  remote_batch=$(ssh "$EULER_TARGET" \
    'mktemp -d "${SCRATCH:?Euler scratch is unavailable}/cdr-sensitivity-50x2.XXXXXX"')
fi
if [[ ! "$remote_batch" =~ ^/[[:alnum:]_./-]+/cdr-sensitivity-50x2\.[[:alnum:]]+$ ]]; then
  printf 'Unexpected Euler scratch path: %s\n' "$remote_batch" >&2
  exit 2
fi
if [[ "$mode" != launch ]]; then
  scp "$archive" "$EULER_TARGET:$remote_batch/"
  printf '%s\n' "$remote_batch" > latest-euler-batch.txt
fi
inventory=$(shasum -a 256 inputs.sha256 | awk '{print $1}')
ssh "$EULER_TARGET" "bash -ls -- $EULER_SOLVER_BATCH $remote_batch $EULER_ACCOUNT $mode $inventory" <<'EULER'
set -euo pipefail
verified="$HOME/zen-runs/$1"
cd "$2"
account=$3
mode=$4
inventory=$5
if [[ "$mode" != launch ]]; then
tar -xzf inputs.tar.gz
fi
printf '%s  inputs.sha256\n' "$inventory" | sha256sum -c --quiet
sha256sum -c --quiet inputs.sha256
if [[ "$mode" != launch ]]; then
df -h .
(cd "$verified" && sha256sum -c --quiet wheel.sha256)
test -x "$verified/solver/bin/python"
if [[ -d wheels ]]; then
  module load stack/2025-06 gcc/12.2.0 python/3.13.0 gurobi/13.0.0
  unset PYTHONPATH PYTHONHOME
  export PYTHONNOUSERSITE=1
  mkdir solver
  cp -a "$verified/solver/." solver/
  solver/bin/python -c 'from pathlib import Path; import sys; assert Path(sys.prefix).resolve() == Path("solver").resolve()'
  wheels=(wheels/*.whl)
  test "${#wheels[@]}" -eq 1
  solver/bin/python -m pip install --no-cache-dir --no-deps --force-reinstall "${wheels[0]}"
  solver/bin/python -m pip check
  solver/bin/python -m pip freeze > installed-packages.txt
  sha256sum "${wheels[0]}" > wheel.sha256
  solver/bin/python - <<'PY'
from importlib.metadata import entry_points, version
from pathlib import Path

from zen_garden.config import Config
from zen_garden.plugin_system.loader import register_plugins

for package, expected in {
    "zen-garden": "3.4.0", "gurobipy": "13.0.0",
    "linopy": "0.6.7", "xarray": "2026.12.0",
}.items():
    actual = version(package)
    if actual != expected:
        raise ValueError(f"{package}: expected {expected}, found {actual}")
names = {"zen_europe_erw_timing", "zen_europe_liming_timing", "zen_europe_olivine_cap"}
entries = [e for e in entry_points(group="zen_garden.plugins") if e.name in names]
if len(entries) != len(names) or {e.name for e in entries} != names:
    raise ValueError(f"Unexpected plugin registrations: {entries}")
for entry in entries:
    if not Path(entry.dist.locate_file("")).resolve().is_relative_to(Path("solver").resolve()):
        raise ValueError(f"{entry.name} loaded from outside the staged solver")
for row in Path("cases.tsv").read_text().splitlines():
    case, parent, _ = row.split("\t")
    path = Path("config") / f"{case}.yaml"
    config = Config.from_file(path, dataset_path=(Path("inputs") / parent).resolve())
    register_plugins(config)
    if (config.solver.name != "gurobi" or config.solver.solver_options.get("Method") != 2
            or config.solver.solver_options.get("Crossover") != 0
            or not config.solver.save_duals or not config.solver.save_parameters):
        raise ValueError(f"Unexpected report solver settings in {path}")
    print(f"{path.name}: solver settings and plugins verified")
PY
else
  ln -s "$verified/solver" solver
  cp "$verified/installed-packages.txt" "$verified/wheel.sha256" .
fi
sbatch --test-only --account="$account" --job-name=cdr-sensitivity run.sbatch
printf '%s %s\n' "$inventory" "$account" > preflight.ok
fi
test "$(cat preflight.ok)" = "$inventory $account"
if [[ "$mode" == preflight ]]; then
  printf 'Preflight passed in %s\n' "$PWD"
  exit 0
fi
if [[ -s array-job.txt ]]; then
  cat array-job.txt
  exit 0
fi
if ! mkdir .submission-started 2>/dev/null; then
  printf 'Submission may already have reached Slurm. Check the queue before retrying.\n' >&2
  exit 1
fi
count=$(wc -l < cases.tsv)
test "$count" -gt 0
job=$(sbatch --parsable --account="$account" --job-name=cdr-sensitivity --array="0-$((count - 1))" run.sbatch)
printf 'Array %s\n' "${job%%;*}" | tee array-job.txt
EULER

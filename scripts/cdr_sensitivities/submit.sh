#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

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
if [[ ! "$remote_batch" =~ ^/[[:alnum:]_./-]+/cdr-sensitivity-50x2\.[[:alnum:]]+$ ]]; then
  printf 'Unexpected Euler scratch path: %s\n' "$remote_batch" >&2
  exit 2
fi
printf '%s\n' "$remote_batch" > latest-euler-batch.txt
scp "$archive" "$EULER_TARGET:$remote_batch/"
ssh "$EULER_TARGET" "bash -ls -- $EULER_SOLVER_BATCH $remote_batch $EULER_ACCOUNT" <<'EULER'
set -euo pipefail
verified="$HOME/zen-runs/$1"
cd "$2"
account=$3
tar -xzf inputs.tar.gz
sha256sum -c --quiet inputs.sha256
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
  solver/bin/python -m pip install --no-deps --force-reinstall "${wheels[0]}"
  solver/bin/python -m pip check
  solver/bin/python -m pip freeze > installed-packages.txt
  sha256sum "${wheels[0]}" > wheel.sha256
else
  ln -s "$verified/solver" solver
  cp "$verified/installed-packages.txt" "$verified/wheel.sha256" .
fi
count=$(wc -l < cases.tsv)
test "$count" -gt 0
sbatch --test-only --account="$account" --job-name=cdr-sensitivity run.sbatch
job=$(sbatch --parsable --account="$account" --job-name=cdr-sensitivity --array="0-$((count - 1))" run.sbatch)
printf 'Array %s\n' "${job%%;*}" | tee array-job.txt
EULER

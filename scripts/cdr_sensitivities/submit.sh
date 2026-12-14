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
remote_batch="cdr-sensitivity-50x2-$(date +%Y%m%d-%H%M%S)"
shasum -a 256 -c inputs.sha256 --quiet
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
archive="$stage/inputs.tar.gz"
COPYFILE_DISABLE=1 tar -czf "$archive" inputs config cases.tsv provenance.yaml \
  cdr_sensitivities.yaml run.sbatch inputs.sha256 submit.sh euler.env.example
ssh "$EULER_TARGET" "mkdir -p ~/zen-runs && mkdir ~/zen-runs/$remote_batch"
printf '%s\n' "$remote_batch" > latest-euler-batch.txt
scp "$archive" "$EULER_TARGET:zen-runs/$remote_batch/"
ssh "$EULER_TARGET" "bash -ls -- $EULER_SOLVER_BATCH $remote_batch $EULER_ACCOUNT" <<'EULER'
set -euo pipefail
verified="$HOME/zen-runs/$1"
cd "$HOME/zen-runs/$2"
account=$3
tar -xzf inputs.tar.gz
sha256sum -c --quiet inputs.sha256
(cd "$verified" && sha256sum -c --quiet wheel.sha256)
test -x "$verified/solver/bin/python"
ln -s "$verified/solver" solver
cp "$verified/installed-packages.txt" "$verified/wheel.sha256" .
count=$(wc -l < cases.tsv)
test "$count" -gt 0
sbatch --test-only --account="$account" --job-name=cdr-sensitivity run.sbatch
job=$(sbatch --parsable --account="$account" --job-name=cdr-sensitivity --array="0-$((count - 1))" run.sbatch)
printf 'Array %s\n' "${job%%;*}" | tee array-job.txt
EULER

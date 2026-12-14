#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

euler=isoumelidis@euler.ethz.ch
verified_batch=cdr-report-s0-s5-20261211-225106
remote_batch="cdr-sensitivity-50x2-$(date +%Y%m%d-%H%M%S)"
shasum -a 256 -c inputs.sha256 --quiet
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
archive="$stage/inputs.tar.gz"
COPYFILE_DISABLE=1 tar -czf "$archive" inputs config cases.tsv provenance.yaml cdr_sensitivities.yaml run.sbatch inputs.sha256 submit.sh
ssh "$euler" "mkdir -p ~/zen-runs && mkdir ~/zen-runs/$remote_batch"
printf '%s\n' "$remote_batch" > latest-euler-batch.txt
scp "$archive" "$euler:zen-runs/$remote_batch/"
ssh "$euler" "bash -ls -- $verified_batch $remote_batch" <<'EULER'
set -euo pipefail
verified="$HOME/zen-runs/$1"
cd "$HOME/zen-runs/$2"
tar -xzf inputs.tar.gz
sha256sum -c --quiet inputs.sha256
(cd "$verified" && sha256sum -c --quiet wheel.sha256)
test -x "$verified/solver/bin/python"
ln -s "$verified/solver" solver
cp "$verified/installed-packages.txt" "$verified/wheel.sha256" .
test "$(wc -l < cases.tsv)" -eq 12
sbatch --test-only --job-name=cdr-sensitivity run.sbatch
job=$(sbatch --parsable --job-name=cdr-sensitivity --array=0-11 run.sbatch)
printf 'Array %s\n' "${job%%;*}" | tee array-job.txt
EULER

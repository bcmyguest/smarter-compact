#!/bin/bash
# runs inside the sandbox: recall.sh <parallel> <out dir> <seeds> <arm=name>...   finished sessions are skipped
cd /sandbox/recall || exit 1
par=$1 out=$2 seeds=$3
shift 3
mkdir -p "$out"
port=4700
for seed in $seeds; do
  for task in kv-R4000 log-L1600 log-L6400 log-L12800; do
    for pair in "$@"; do
      port=$((port + 1))
      run="$out/$task-s$seed-${pair%%=*}"
      [ -f "$run/meta.json" ] && continue
      echo "${pair#*=} inbox/$task-s$seed $run $port"
    done
  done
done | xargs -P "$par" -L 1 /opt/venv/bin/python run.py
find "$out" -maxdepth 2 -name meta.json | wc -l

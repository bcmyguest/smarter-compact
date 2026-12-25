#!/bin/bash
# runs inside the sandbox: mixed.sh <parallel> <out dir> <name=arm>...   seeds m21-m24, two sessions each; finished ones are skipped
cd /sandbox/bench/mixed || exit 1
par=$1 out=$2
shift 2
mkdir -p "$out"
port=5000
for task in m21 m22 m23 m24; do
  for rep in a b; do
    for pair in "$@"; do
      port=$((port + 1))
      run="$out/$task$rep-${pair%%=*}"
      [ -f "$run/meta.json" ] && continue
      echo "${pair#*=} inbox/$task $run $port"
    done
  done
done | xargs -P "$par" -L 1 /opt/venv/bin/python run.py
find "$out" -maxdepth 2 -name meta.json | wc -l

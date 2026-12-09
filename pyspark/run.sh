#!/bin/bash
# Run every test job once inside the test image and write one JSON with times and result digests.
# Usage (host): docker run --rm --platform linux/arm64 -v $PWD:/w -w /w pyspark-test:arm64 ./run.sh out/arm64.json
# Env: SCALE (1 = published size), DRIVER_MEM (default 8g), JOB_TIMEOUT (seconds, default 3600), JOBS, EXAMPLES
set -uo pipefail
OUT=${1:-out/$(uname -m).json}
JOBS=${JOBS:-"etl python_udf pandas_udf sklearn_infer ml_pipeline"}
# Unmodified examples shipped in the Spark image; only ones with a fixed seed or no randomness
EXAMPLES=${EXAMPLES:-"ml/kmeans_example.py ml/bisecting_k_means_example.py ml/fpgrowth_example.py ml/pca_example.py ml/gaussian_mixture_example.py sql/basic.py"}
EX=/opt/spark/examples/src/main/python
W=$(cd "$(dirname "$0")" && pwd); LOG=$(mktemp -d); mkdir -p "$(dirname "$OUT")"
submit() { timeout "${JOB_TIMEOUT:-3600}" /opt/spark/bin/spark-submit --master "local[*]" --driver-memory "${DRIVER_MEM:-8g}" \
  --conf spark.ui.enabled=false --py-files "$W/jobs/common.py" "$@"; }
for j in $JOBS; do
  t0=$(date +%s%N); submit "$W/jobs/$j.py" >"$LOG/$j.out" 2>"$LOG/$j.err"; rc=$?
  echo "$j $rc $(( ($(date +%s%N) - t0) / 1000000 ))" >>"$LOG/times"; echo "job $j rc=$rc" >&2
done
for e in $EXAMPLES; do
  n=example:$e; f=$(echo "$e" | tr / _)
  ( cd /opt/spark && t0=$(date +%s%N); submit "$EX/$e" >"$LOG/$f.out" 2>"$LOG/$f.err"; rc=$?
    echo "$n $rc $(( ($(date +%s%N) - t0) / 1000000 ))" >>"$LOG/times" ); echo "$n done" >&2
done
python3 "$(dirname "$0")/summarize.py" "$LOG" >"$OUT" && echo "wrote $OUT" >&2

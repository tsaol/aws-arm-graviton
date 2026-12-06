#!/bin/bash
# Launch one ClickHouse ClickBench test box. Usage: AWS_REGION=... SUBNET_ID=... SG_ID=... PROFILE=... ./launch.sh m8g.4xlarge
# Test settings (defaults = the published run): TAG ROUNDS RUNS DUR (CONC_LIST defaults to N/2 N 2N for N vCPU).
# Everything else: ../common/launch.sh
set -euo pipefail
TAG=${TAG:-26.8.56.12}; ROUNDS=${ROUNDS:-3}; RUNS=${RUNS:-5}; DUR=${DUR:-120}
HERE=$(cd "$(dirname "$0")" && pwd)
ID=chbench FILES="bench.sh summary.py" \
BENCH_ENV="TAG=$TAG ROUNDS=$ROUNDS RUNS=$RUNS DUR=$DUR${CONC_LIST:+ CONC_LIST=\"$CONC_LIST\"}" \
  exec "$HERE/../common/launch.sh" "$HERE" "${1:?usage: launch.sh <instance-type>}"

#!/bin/bash
# Launch one StarRocks SSB test box. Usage: AWS_REGION=... SUBNET_ID=... SG_ID=... PROFILE=... ./launch.sh r8g.4xlarge
# Test settings (defaults = the published run): SF CONC_LIST DUR RUNS ROUNDS TAG. Everything else: ../common/launch.sh
set -euo pipefail
SF=${SF:-100}; CONC_LIST=${CONC_LIST:-8 16 32}; DUR=${DUR:-120}; RUNS=${RUNS:-5}; ROUNDS=${ROUNDS:-3}; TAG=${TAG:-4.1.8}
HERE=$(cd "$(dirname "$0")" && pwd)
ID=srbench FILES="bench.sh summary.py" \
BENCH_ENV="SF=$SF CHUNKS=16 CONC_LIST=\"$CONC_LIST\" DUR=$DUR RUNS=$RUNS ROUNDS=$ROUNDS TAG=$TAG" \
  exec "$HERE/../common/launch.sh" "$HERE" "${1:?usage: launch.sh <instance-type>}"

#!/bin/bash
# Launch one PySpark test box. Usage: AWS_REGION=... SUBNET_ID=... SG_ID=... PROFILE=... ./launch.sh m8g.2xlarge
# Test settings: SCALE_CHECK (1) SCALE (5) ROUNDS (3). Everything else: ../common/launch.sh
set -euo pipefail
SCALE_CHECK=${SCALE_CHECK:-1}; SCALE=${SCALE:-5}; ROUNDS=${ROUNDS:-3}
HERE=$(cd "$(dirname "$0")" && pwd)
ID=pysbench VOL_GB=${VOL_GB:-60} VOL_IOPS=${VOL_IOPS:-3000} VOL_MBPS=${VOL_MBPS:-250} MAX_HOURS=${MAX_HOURS:-3} \
FILES="bench.sh Dockerfile requirements-jobs.txt run.sh summarize.py $(cd "$HERE" && echo jobs/*.py)" \
BENCH_ENV="SCALE_CHECK=$SCALE_CHECK SCALE=$SCALE ROUNDS=$ROUNDS" \
  exec "$HERE/../common/launch.sh" "$HERE" "${1:?usage: launch.sh <instance-type>}"

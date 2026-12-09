#!/bin/bash
# Runs on an EC2 test box (Amazon Linux 2023) as root in /root/$ID, started by ../common/launch.sh.
# 1) build the test image, 2) one run at SCALE_CHECK to compare results across machines,
# 3) ROUNDS timed runs at SCALE. Writes res/summary.json at the end. Safe to re-run: finished steps are skipped.
# Env: SCALE_CHECK (default 1), SCALE (default 5), ROUNDS (default 3), SPARK_IMAGE (default in Dockerfile)
set -euo pipefail
cd "$WORK"; mkdir -p res
SCALE_CHECK=${SCALE_CHECK:-1}; SCALE=${SCALE:-5}; ROUNDS=${ROUNDS:-3}
log() { echo "$(date -u +%FT%TZ) $*" >> progress.log; }
command -v docker >/dev/null || { log "install docker"; dnf install -y -q docker; }
systemctl is-active --quiet docker || systemctl start docker
if ! docker image inspect pyspark-test >/dev/null 2>&1; then
  log "build image"; docker build -q ${SPARK_IMAGE:+--build-arg SPARK_IMAGE=$SPARK_IMAGE} -t pyspark-test . >/dev/null
fi
MEM_GB=$(( $(awk '/MemTotal/{print $2}' /proc/meminfo) / 1048576 ))
export DRIVER_MEM=$(( MEM_GB / 2 ))g   # local mode: the driver JVM is also the executor; leave room for Python workers
run() { docker run --rm -u root -e SCALE="$1" -e DRIVER_MEM -e JOB_TIMEOUT=1800 -v "$WORK":/w -w /w pyspark-test bash run.sh "res/$2.json" 2>>run-jobs.log; }
[ -f res/check.json ] || { log "check run, scale $SCALE_CHECK"; run "$SCALE_CHECK" check; }
for r in $(seq 1 "$ROUNDS"); do
  [ -f "res/r$r.json" ] || { log "round $r/$ROUNDS, scale $SCALE"; run "$SCALE" "r$r"; }
done
TOKEN=$(curl -s -m 2 -X PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 60")
export ITYPE=$(curl -s -m 2 -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/instance-type)
python3 - <<'PY' > res/summary.tmp
import glob, json, os, platform, re, subprocess
sh = lambda c: subprocess.run(c, shell=True, capture_output=True, text=True).stdout.strip()
load = lambda f: json.load(open(f))
check = load("res/check.json")
rnum = lambda f: int(re.fullmatch(r"res/r(\d+)\.json", f).group(1))
rounds = [load(f) for f in sorted((f for f in glob.glob("res/r*.json") if re.fullmatch(r"res/r\d+\.json", f)), key=rnum)]
for r in rounds:  # timed rounds: keep times and digests, drop the full results (they are in check)
    for j in r["jobs"].values():
        j.pop("result", None)
print(json.dumps({"schema": 1, "workload": "pyspark", "instance_type": os.environ["ITYPE"], "arch": platform.machine(),
                  "cpu": sh("lscpu | grep -m1 'Model name' | tr -s ' '"), "nproc": os.cpu_count(), "kernel": platform.release(),
                  "docker": sh("docker --version"), "driver_mem": os.environ["DRIVER_MEM"],
                  "check": check, "rounds": rounds}, indent=1))
PY
mv res/summary.tmp res/summary.json; log "done"

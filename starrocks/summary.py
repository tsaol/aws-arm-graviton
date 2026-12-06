#!/usr/bin/env python3
"""Build res/summary.json on the test box from the raw files bench.sh writes.
Env (set by bench.sh): WORK SF ROUNDS DUR CONC_LIST ITYPE"""
import glob, json, os, platform, statistics, subprocess

E = os.environ
WORK, ROUNDS, DUR = E["WORK"], int(E["ROUNDS"]), int(E["DUR"])
CONC_LIST = [int(x) for x in E["CONC_LIST"].split()]
sh = lambda c: subprocess.run(c, shell=True, capture_output=True, text=True).stdout.strip()


def single(f):
    out = {}
    for line in open(f):
        q, h, ts = line.strip().split(",", 2)
        t = [int(x) for x in ts.split()]
        out[q] = {"md5": h, "median_ms": statistics.median(t), "min_ms": min(t), "runs_ms": t}
    return out


def conc(prefix, n):
    lat, ok, tot = [], 0, 0
    for f in glob.glob(prefix + "_*.txt"):
        for line in open(f):
            q, ms, k = line.split()
            tot += 1; ok += int(k); lat.append(int(ms))
    lat.sort()
    pct = lambda p: lat[min(len(lat) - 1, int(len(lat) * p))] if lat else None
    return {"clients": n, "dur_s": DUR, "queries": tot, "ok": ok, "qps": round(ok / DUR, 3),
            "p50_ms": pct(.5), "p95_ms": pct(.95), "p99_ms": pct(.99)}


rounds = []
for r in range(1, ROUNDS + 1):
    s = single(f"{WORK}/res/single_r{r}.csv")
    rounds.append({"round": r, "single": s,
                   "single_total_median_ms": sum(v["median_ms"] for v in s.values()),
                   "conc": {str(n): conc(f"{WORK}/res/conc_r{r}_c{n}", n) for n in CONC_LIST}})
cold = {}
if os.path.exists(f"{WORK}/res/cold.csv"):
    for line in open(f"{WORK}/res/cold.csv"):
        q, ms = line.strip().split(",")
        cold[q] = int(ms)
mem_kib = int(sh("grep MemTotal /proc/meminfo | awk '{print $2}'") or 0)
last, top = rounds[-1], str(max(CONC_LIST))
print(json.dumps({
    "schema": 2, "instance_type": E.get("ITYPE"),
    "arch": platform.machine(), "cpu": sh("lscpu | grep -E 'Model name|^CPU\\(s\\)' | tr -s ' '"),
    "kernel": platform.release(), "docker": sh("docker --version"),
    "starrocks": sh("mysql -h127.0.0.1 -P9030 -uroot -N -e 'select current_version()'"),
    "sf": int(E["SF"]), "load": json.load(open(f"{WORK}/res/load.json")),
    "be_storage": sh("docker exec sr du -sh /data/deploy/starrocks/be/storage | cut -f1"),
    "mem_total_gib": round(mem_kib / 1048576, 1),
    "rounds": rounds, "cold_ms": cold, "cold_total_ms": sum(cold.values()) if cold else None,
    # schema-1 compatible fields (last round, highest concurrency)
    "single": last["single"], "single_total_median_ms": last["single_total_median_ms"], "conc": last["conc"][top],
}, indent=1))

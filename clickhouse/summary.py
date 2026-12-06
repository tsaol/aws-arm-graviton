#!/usr/bin/env python3
"""Build res/summary.json on the test box from the raw files bench.sh writes.
Env (set by bench.sh): WORK ROUNDS DUR CONC_LIST ITYPE"""
import glob, json, os, platform, statistics, subprocess

E = os.environ
WORK, ROUNDS, DUR = E["WORK"], int(E["ROUNDS"]), int(E["DUR"])
CONC_LIST = [int(x) for x in E["CONC_LIST"].split()]
sh = lambda c: subprocess.run(c, shell=True, capture_output=True, text=True).stdout.strip()
q = lambda sql: subprocess.run(["curl", "-s", "http://127.0.0.1:8123/", "--data-binary", sql], capture_output=True, text=True).stdout.strip()


def single(f):
    out = {}
    for line in open(f):
        name, h, ts = line.strip().split(",", 2)
        allt = [int(x) for x in ts.split()]
        t = [x for x in allt if x >= 0]  # -1 = failed run
        if not t:
            raise SystemExit(f"{f}: every timed run of {name} failed")
        out[name] = {"md5": h, "median_ms": statistics.median(t), "min_ms": min(t), "runs_ms": allt, "failed_runs": len(allt) - len(t)}
    return out


def conc(prefix, n):
    lat, ok, tot = [], 0, 0
    for f in glob.glob(prefix + "_*.txt"):
        for line in open(f):
            _, ms, k = line.split()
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
        name, ms = line.strip().split(",")
        cold[name] = int(ms)
results = {os.path.basename(f)[:-4]: open(f, errors="replace").read() for f in sorted(glob.glob(f"{WORK}/res/q*.out"))}
mem_kib = int(sh("grep MemTotal /proc/meminfo | awk '{print $2}'") or 0)
print(json.dumps({
    "schema": 2, "workload": "clickbench", "instance_type": E.get("ITYPE"),
    "arch": platform.machine(), "nproc": os.cpu_count(), "cpu": sh("lscpu | grep -E 'Model name|^CPU\\(s\\)' | tr -s ' '"),
    "kernel": platform.release(), "docker": sh("docker --version"), "clickhouse": q("SELECT version()"),
    "load": json.load(open(f"{WORK}/res/load.json")), "mem_total_gib": round(mem_kib / 1048576, 1),
    "rounds": rounds, "cold_ms": cold, "cold_total_ms": sum(v for v in cold.values() if v >= 0) if cold else None,
    "cold_failed": [k for k, v in cold.items() if v < 0], "results": results,
}, indent=1))

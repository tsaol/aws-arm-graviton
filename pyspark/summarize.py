#!/usr/bin/env python3
"""Turn the logs of run.sh into one JSON: environment, and per job rc, seconds and result digests."""
import hashlib, importlib.metadata as md, json, os, platform, subprocess, sys

LOG = sys.argv[1]


def rnd(v):
    if isinstance(v, float):
        return float(f"{v:.9g}")
    if isinstance(v, list):
        return [rnd(x) for x in v]
    if isinstance(v, dict):
        return {k: rnd(x) for k, x in v.items()}
    return v


h = lambda s: hashlib.md5(s.encode()).hexdigest()
jobs = {}
for line in open(f"{LOG}/times"):
    name, rc, secs = line.split()
    stem = name.split(":", 1)[1].replace("/", "_") if name.startswith("example:") else name
    out = open(f"{LOG}/{stem}.out").read().splitlines()
    j = {"rc": int(rc), "secs": round(int(secs) / 1000, 2)}
    if name.startswith("example:"):
        # examples print tables and lists; compare the sorted stdout lines
        lines = sorted(l.rstrip() for l in out if l.strip())
        j.update(exact=h("\n".join(lines)), lines=len(lines))
    else:
        res = [l[7:] for l in out if l.startswith("RESULT ")]
        if len(res) == 1:
            r = json.loads(res[0])
            j.update(exact=h(res[0]), round=h(json.dumps(rnd(r), sort_keys=True)), result=r)
        else:
            j["error"] = (open(f"{LOG}/{stem}.err").read()[-2000:])
    jobs[name] = j
ver = lambda p: md.version(p) if p in {d.metadata["Name"].lower() for d in md.distributions()} else None
print(json.dumps({"schema": 1, "arch": platform.machine(), "nproc": os.cpu_count(),
                  "cpu": subprocess.run("(lscpu 2>/dev/null || cat /proc/cpuinfo) | grep -m1 -iE \"model name|CPU part\" | tr -s \" \\t\" \" \"", shell=True, capture_output=True, text=True).stdout.strip(),
                  "python": platform.python_version(), "spark": open("/opt/spark/RELEASE").read().split()[1] if os.path.exists("/opt/spark/RELEASE") else ver("pyspark"),
                  "java": subprocess.run("java -version 2>&1 | head -1", shell=True, capture_output=True, text=True).stdout.strip(),
                  "libs": {p: ver(p) for p in ["numpy", "pandas", "pyarrow", "scipy", "scikit-learn"]},
                  "scale": float(os.environ.get("SCALE", "1")), "jobs": jobs}, indent=1))

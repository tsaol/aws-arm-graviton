#!/usr/bin/env python3
"""Run a whole test fleet: launch every (instance type, repetition), watch progress over SSM,
fetch res/summary.json when a box finishes, check it, save it, and terminate the box.

Usage:
  AWS_REGION=... SUBNET_ID=... SG_ID=... PROFILE=... \
  python3 common/fleet.py --workload clickhouse --id chbench \
      --types m8g.4xlarge,m7i.4xlarge --reps 3 --out clickhouse/results/2026-12-06

- Launch goes through <workload>/launch.sh. On a quota or capacity error the remaining launches wait
  for the next cycle, so a fleet larger than the vCPU quota runs in waves (finished boxes free quota).
- A box is a "problem" when its systemd unit is no longer running and there is no summary.json,
  or when it runs longer than --max-hours. Problem boxes are NOT terminated (look first, then terminate).
- State is kept in --state (default <out>/.fleet-state.json, not for publishing), so the script can be restarted.
"""
import argparse, base64, datetime, gzip, json, os, re, subprocess, sys, time

ap = argparse.ArgumentParser()
ap.add_argument("--workload", required=True); ap.add_argument("--id", required=True)
ap.add_argument("--types", required=True); ap.add_argument("--reps", type=int, default=3)
ap.add_argument("--out", required=True); ap.add_argument("--state")
ap.add_argument("--max-hours", type=float, default=4); ap.add_argument("--poll", type=int, default=120)
A = ap.parse_args()
REG = os.environ.get("AWS_REGION") or sys.exit("set AWS_REGION (and SUBNET_ID SG_ID PROFILE)")
for v in ("SUBNET_ID", "SG_ID", "PROFILE"):
    os.environ.get(v) or sys.exit(f"set {v}")
LAUNCH = os.path.join(os.path.abspath(A.workload), "launch.sh")
STATE = A.state or os.path.join(A.out, ".fleet-state.json")
JOBS = [(t, r) for r in range(1, A.reps + 1) for t in A.types.split(",")]
os.makedirs(A.out, exist_ok=True)
st = json.load(open(STATE)) if os.path.exists(STATE) else {}
save = lambda: json.dump(st, open(STATE, "w"), indent=1)
log = lambda *a: print(datetime.datetime.now().astimezone().strftime("%H:%M"), *a, flush=True)
aws = lambda *a: subprocess.run(["aws", "--region", REG, *a], capture_output=True, text=True)
W = f"/root/{A.id}"


def ssm(iids, cmd, tries=40):
    """Run one shell command on many boxes; returns {instance_id: stdout} for those that answered."""
    r = aws("ssm", "send-command", "--instance-ids", *iids, "--document-name", "AWS-RunShellScript",
            "--timeout-seconds", "120", "--parameters", json.dumps({"commands": [cmd]}),
            "--query", "Command.CommandId", "--output", "text")
    if r.returncode:
        return {}
    cid, out = r.stdout.strip(), {}
    for _ in range(tries):  # one API call per poll for all boxes
        time.sleep(4)
        if len(iids) == 1:  # full output (up to 24,000 chars); the list call below cuts output at 2,500
            g = aws("ssm", "get-command-invocation", "--command-id", cid, "--instance-id", iids[0], "--output", "json")
            if g.returncode == 0 and json.loads(g.stdout)["Status"] not in ("Pending", "InProgress", "Delayed"):
                return {iids[0]: json.loads(g.stdout).get("StandardOutputContent", "")}
            continue
        g = aws("ssm", "list-command-invocations", "--command-id", cid, "--details", "--output", "json")
        if g.returncode:
            continue
        inv = json.loads(g.stdout)["CommandInvocations"]
        for d in inv:
            if d["Status"] not in ("Pending", "InProgress", "Delayed"):
                out[d["InstanceId"]] = (d.get("CommandPlugins") or [{}])[0].get("Output", "")
        if len(inv) == len(iids) and len(out) == len(iids):
            break
    return out

def fetch(iid):
    """summary.json can be larger than the 24,000-character SSM output limit: read it gzip+base64 in chunks."""
    enc = f"gzip -9c {W}/res/summary.json | base64 -w0"
    n = ssm([iid], f"{enc} | wc -c").get(iid, "").strip()
    if not n.isdigit():
        return None
    n = int(n)
    b = "".join(ssm([iid], f"{enc} | cut -c{a + 1}-{min(a + 20000, n)}").get(iid, "").strip() for a in range(0, n, 20000))
    return json.loads(gzip.decompress(base64.b64decode(b))) if len(b) == n else None


while True:
    for t, r in JOBS:  # launch what is still pending; stop this cycle at the first refusal
        k = f"{t}-{r}"
        if k in st:
            continue
        fam, size = t.split(".")
        p = subprocess.run([LAUNCH, t], env=dict(os.environ, NAME=f"{A.id}-{fam}-{size.replace('xlarge', 'xl')}-{r}"),
                           capture_output=True, text=True)
        m = re.match(r"(i-[0-9a-f]+)", p.stdout.strip())
        if not m:
            e = re.search(r"\(([A-Za-z]+)\)", p.stderr + p.stdout)
            log("launch waits:", k, e.group(1) if e else (p.stderr + p.stdout)[-200:].strip())
            break
        st[k] = {"iid": m.group(1), "state": "running", "t0": time.time()}; save(); log("launched", k, m.group(1))
    run = {k: v for k, v in st.items() if v["state"] == "running"}
    if run:
        res = ssm([v["iid"] for v in run.values()],
                  f"systemctl is-active {A.id}.service; test -f {W}/res/summary.json && echo SUMMARY; tail -1 {W}/progress.log 2>/dev/null")
        for k, v in run.items():
            o = res.get(v["iid"])
            if o is None:
                continue  # booting or SSM not registered yet
            lines = o.strip().splitlines()
            v["last"] = lines[-1][-160:] if lines else ""
            if "SUMMARY" in lines:
                d = fetch(v["iid"])
                if d and d.get("instance_type") == k.rsplit("-", 1)[0] and d.get("rounds"):
                    json.dump(d, open(os.path.join(A.out, f"{k}.json"), "w"), indent=1)
                    v["min"] = round((time.time() - v["t0"]) / 60)
                    if aws("ec2", "terminate-instances", "--instance-ids", v["iid"]).returncode == 0:
                        v["state"] = "done"; log("done", k, f"{v['min']} min, result saved, instance terminated")
                    else:
                        log("result saved but terminate failed, will retry:", k, v["iid"])
                else:
                    log("fetch failed, will retry:", k)
            elif (lines and lines[0] in ("inactive", "failed")) or time.time() - v["t0"] > A.max_hours * 3600:
                v["state"] = "problem"; log("PROBLEM", k, v["iid"], v["last"], "(left running for a look)")
        save()
    c = {s: sum(v["state"] == s for v in st.values()) for s in ("running", "done", "problem")}
    log(f"{len(JOBS)} jobs: launched {len(st)}, running {c['running']}, done {c['done']}, problem {c['problem']}")
    if c["done"] + c["problem"] == len(JOBS):
        log("FLEET FINISHED"); break
    time.sleep(A.poll)

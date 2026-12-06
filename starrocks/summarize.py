#!/usr/bin/env python3
"""Turn results/<run>/<instance>.json into a Markdown comparison (stdout).
Usage: python3 summarize.py results/2026-12-05-pre results/2026-12-05-pre/prices.json
prices.json: {"r8g.4xlarge": 1.13696, ...}  (USD/h on-demand)"""
import json, sys, glob, os
run, prices = sys.argv[1], json.load(open(sys.argv[2]))
D = {os.path.basename(f)[:-5]: json.load(open(f)) for f in sorted(glob.glob(f"{run}/*.json")) if not f.endswith("prices.json")}
PAIRS = [("r8g.4xlarge", "r7i.4xlarge"), ("m8g.4xlarge", "m7i.4xlarge"), ("m9g.4xlarge", "m7i.4xlarge"), ("m9g.4xlarge", "m8g.4xlarge")]
qs = list(next(iter(D.values()))["single"])
same = all(len({d["single"][q]["md5"] for d in D.values()}) == 1 for q in qs)
cpu = lambda d: ([l.split(":", 1)[1].strip() for l in d.get("cpu", "").splitlines() if "Model name" in l] or ["unknown"])[-1]
out = [f"查询结果核对：{len(D)} 台机器的 13 条查询结果 md5 {'完全一致' if same else '**不一致**'}。", "",
       "| 实例 | CPU | USD/h | 导入 lineorder (s) | 导入 MB/s | 13 条查询合计 (ms) | 32 并发 QPS | 并发 P95 (ms) | 每千次查询成本 (USD) |",
       "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
for k, d in D.items():
    p = prices[k]; q = d["conc"]["qps"]
    out.append(f"| {k} | {cpu(d)} | {p:.3f} | {d['load']['lineorder_s']:.0f} | {d['load']['MBps']:.0f} | {d['single_total_median_ms']:.0f} | {q:.2f} | {d['conc']['p95_ms']} | {p/3600/q*1000:.3f} |")
out += ["", "| 对比 | 单查询总时间加速 | QPS 提升 | 每查询成本下降 |", "| --- | --- | --- | --- |"]
for a, b in PAIRS:
    if a in D and b in D:
        A, B = D[a], D[b]
        sp = B["single_total_median_ms"] / A["single_total_median_ms"]
        qp = A["conc"]["qps"] / B["conc"]["qps"]
        ca, cb = prices[a] / A["conc"]["qps"], prices[b] / B["conc"]["qps"]
        out.append(f"| {a} 对 {b} | {sp:.2f} 倍 | {qp-1:+.0%} | {1-ca/cb:.0%} |")
names = list(D)
out += ["", "每条查询的中位延迟 (ms)：", "", "| 查询 | " + " | ".join(names) + " |", "| --- |" + " --- |" * len(names)]
for q in qs:
    out.append(f"| {q} | " + " | ".join(f"{D[k]['single'][q]['median_ms']:.0f}" for k in names) + " |")
print("\n".join(out))

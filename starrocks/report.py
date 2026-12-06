#!/usr/bin/env python3
"""Statistics + figures for a multi-instance, multi-round run.

Usage: python3 report.py results/<run> [--prices results/<run>/prices.json]
Input : results/<run>/<type>-<rep>.json   (schema 2, written by bench.sh/summary.py)
Output: results/<run>/DATA.md (tables) and results/<run>/fig/*.png
Stats : each instance value = mean over its rounds; per type = mean, SD, 95% CI (t, n-1)
        across instances; ratios = ratio of type means with a bootstrap 95% CI
        (resampling instances within each type, 20k draws, fixed seed).
Needs matplotlib + numpy (only for figures)."""
import glob, json, os, random, statistics, sys

RUN = sys.argv[1]
PRICES = json.load(open(sys.argv[sys.argv.index("--prices") + 1] if "--prices" in sys.argv else f"{RUN}/prices.json"))
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
       15: 2.131, 20: 2.086, 30: 2.042}  # two-sided 95% t; df not listed -> next smaller listed df (conservative)
t95 = lambda df: T95[max(k for k in T95 if k <= df)]
VENDOR = lambda t: {"g": "Graviton", "i": "Intel"}[t[2]]  # unknown vendor letter -> KeyError on purpose
CHIP = {"r8g": "AWS Graviton4", "m8g": "AWS Graviton4", "m9g": "AWS Graviton5",
        "r7i": "4th Gen Intel Xeon Scalable (Platinum 8488C)", "m7i": "4th Gen Intel Xeon Scalable (Platinum 8488C)",
        "r8i": "Intel Xeon 6 (6975P-C)", "m8i": "Intel Xeon 6 (6975P-C)"}
ORDER = ["r8g", "r8i", "r7i", "m9g", "m8g", "m8i", "m7i"]

runs = {}
for f in sorted(glob.glob(f"{RUN}/*-*.json")):
    d = json.load(open(f))
    if d.get("schema") != 2:
        continue
    fam = d["instance_type"].split(".")[0]
    runs.setdefault(fam, []).append(d)
fams = [f for f in ORDER if f in runs] + sorted(set(runs) - set(ORDER))
CONC = sorted(int(k) for k in runs[fams[0]][0]["rounds"][0]["conc"])
TOP = str(CONC[-1])


def inst_metrics(d):
    rs = d["rounds"]
    m = {"single_total_ms": statistics.mean(r["single_total_median_ms"] for r in rs),
         "load_s": d["load"]["lineorder_s"], "load_MBps": d["load"]["MBps"],
         "cold_total_ms": d.get("cold_total_ms"),
         "round_cv_single": statistics.pstdev([r["single_total_median_ms"] for r in rs]) / statistics.mean([r["single_total_median_ms"] for r in rs])}
    for c in CONC:
        m[f"qps_{c}"] = statistics.mean(r["conc"][str(c)]["qps"] for r in rs)
        m[f"p95_{c}"] = statistics.mean(r["conc"][str(c)]["p95_ms"] for r in rs)
        m[f"ok_{c}"] = sum(r["conc"][str(c)]["ok"] for r in rs) / max(1, sum(r["conc"][str(c)]["queries"] for r in rs))
    m["usd_per_1k"] = PRICES[d["instance_type"]] / 3600 / m[f"qps_{TOP}"] * 1000
    m["q"] = {q: statistics.mean(r["single"][q]["median_ms"] for r in rs) for q in rs[0]["single"]}
    return m


M = {f: [inst_metrics(d) for d in runs[f]] for f in fams}


def agg(f, key):
    v = [m[key] for m in M[f] if m[key] is not None]
    if not v:
        return None
    mu = statistics.mean(v); sd = statistics.stdev(v) if len(v) > 1 else 0.0
    ci = t95(len(v) - 1) * sd / len(v) ** 0.5 if len(v) > 1 else 0.0
    return {"mean": mu, "sd": sd, "ci": ci, "cv": sd / mu if mu else 0, "n": len(v)}


def boot_ratio(fa, fb, key, higher_better, draws=20000):
    """ratio > 1 means fa is better than fb. Returns (point, lo, hi)."""
    a = [m[key] for m in M[fa]]; b = [m[key] for m in M[fb]]
    f = (lambda x, y: x / y) if higher_better else (lambda x, y: y / x)
    pt = f(statistics.mean(a), statistics.mean(b))
    rnd = random.Random(42); rs = []
    for _ in range(draws):
        ra = [rnd.choice(a) for _ in a]; rb = [rnd.choice(b) for _ in b]
        rs.append(f(statistics.mean(ra), statistics.mean(rb)))
    rs.sort()
    return pt, rs[int(.025 * draws)], rs[int(.975 * draws)]


# --- correctness: md5 of every query on every instance and round
md5s = {}
for f in fams:
    for d in runs[f]:
        for r in d["rounds"]:
            for q, v in r["single"].items():
                md5s.setdefault(q, set()).add(v["md5"])
n_inst = sum(len(runs[f]) for f in fams)
md5_ok = all(len(s) == 1 for s in md5s.values())

fmt = lambda a, p=0: "—" if a is None else f"{a['mean']:,.{p}f} ± {a['ci']:,.{p}f}"
L = [f"# 数据表：{os.path.basename(RUN)}", "",
     f"- 实例数：{n_inst}（{len(fams)} 种机型，每种 {', '.join(str(len(runs[f])) for f in fams)} 台）；每台 {len(runs[fams[0]][0]['rounds'])} 轮。",
     f"- 结果核对：{len(md5s)} 条查询 × {n_inst} 台 × 每轮，md5 {'全部一致' if md5_ok else '**有不一致**'}。",
     "- 表中 `a ± b` = 机型均值 ± 95% 置信区间半宽（t 分布，按实例计算，n = 每种机型台数）。", ""]

L += ["## 1. 机型", "", "| 机型 | 厂商 / 处理器 | vCPU | 物理核 | 内存 (GiB) | 按需 USD/h |", "| --- | --- | --- | --- | --- | --- |"]
for f in fams:
    d = runs[f][0]; t = d["instance_type"]
    cores = 16 if VENDOR(t) == "Graviton" else 8  # 4xlarge only: from describe-instance-types (Intel 8 cores x 2 threads)
    L.append(f"| {t} | {CHIP.get(f, '')} | 16 | {cores} | {d['mem_total_gib']:.0f} | {PRICES[t]:.4f} |")

L += ["", f"## 2. 主要指标（{TOP} 并发 = 2 × vCPU）", "",
      f"| 机型 | 13 条查询合计 (ms) | QPS @{TOP} | P95 @{TOP} (ms) | 每千次查询 USD | 导入 6 亿行 (s) | 冷数据 13 条合计 (ms) | 轮间 CV |",
      "| --- | --- | --- | --- | --- | --- | --- | --- |"]
for f in fams:
    L.append(f"| {runs[f][0]['instance_type']} | {fmt(agg(f, 'single_total_ms'))} | {fmt(agg(f, f'qps_{TOP}'), 2)} | {fmt(agg(f, f'p95_{TOP}'))} | "
             f"{fmt(agg(f, 'usd_per_1k'), 4)} | {fmt(agg(f, 'load_s'), 1)} | {fmt(agg(f, 'cold_total_ms'))} | {agg(f, 'round_cv_single')['mean']:.1%} |")

L += ["", "## 3. 并发扫描：QPS", "", "| 机型 | " + " | ".join(f"{c} 并发" for c in CONC) + " | 成功率 |", "| --- |" + " --- |" * (len(CONC) + 1)]
for f in fams:
    ok = min(agg(f, f"ok_{c}")["mean"] for c in CONC)
    L.append(f"| {runs[f][0]['instance_type']} | " + " | ".join(fmt(agg(f, f'qps_{c}'), 2) for c in CONC) + f" | {ok:.1%} |")

PAIRS = [("r8g", "r7i"), ("r8g", "r8i"), ("m8g", "m7i"), ("m8g", "m8i"),
         ("m9g", "m8i"), ("m9g", "m7i"), ("m9g", "m8g"), ("r8g", "m9g")]
L += ["", "## 4. 两两对比（比值 > 1 表示前者更好；括号内为 bootstrap 95% 置信区间）", "",
      "| 对比 | 单查询速度 | QPS @" + TOP + " | 性价比（每查询成本倒数） | 导入速度 |", "| --- | --- | --- | --- | --- |"]
ratios = {}
for a, b in PAIRS:
    if a in M and b in M:
        r1 = boot_ratio(a, b, "single_total_ms", False); r2 = boot_ratio(a, b, f"qps_{TOP}", True)
        r3 = boot_ratio(a, b, "usd_per_1k", False); r4 = boot_ratio(a, b, "load_s", False)
        ratios[f"{a}/{b}"] = {"speed": r1, "qps": r2, "price_perf": r3, "load": r4}
        c = lambda r: f"{r[0]:.2f}×（{r[1]:.2f}–{r[2]:.2f}）"
        L.append(f"| {a} 对 {b} | {c(r1)} | {c(r2)} | {c(r3)} | {c(r4)} |")

qs = list(M[fams[0]][0]["q"])
L += ["", "## 5. 每条查询的热数据延迟中位数 (ms，机型均值)", "", "| 查询 | " + " | ".join(fams) + " |", "| --- |" + " --- |" * len(fams)]
for q in qs:
    L.append(f"| {q} | " + " | ".join(f"{statistics.mean(m['q'][q] for m in M[f]):.0f}" for f in fams) + " |")

L += ["", "## 6. 每台实例", "", "| 实例 | 13 条合计 (ms) | QPS @" + TOP + " | 导入 (s) | 冷数据 (ms) | BE 数据 | StarRocks |", "| --- | --- | --- | --- | --- | --- | --- |"]
for f in fams:
    for i, (d, m) in enumerate(zip(runs[f], M[f]), 1):
        L.append(f"| {d['instance_type']} #{i} | {m['single_total_ms']:.0f} | {m[f'qps_{TOP}']:.2f} | {m['load_s']:.1f} | {m['cold_total_ms'] or '—'} | {d['be_storage']} | {d['starrocks']} |")
d0 = runs[fams[0]][0]
L += ["", f"环境：AMI 为 AL2023 最新版（arm64 / x86_64 各一），内核 {d0['kernel']}，{d0['docker']}，SF{d0['sf']}。"]
open(f"{RUN}/DATA.md", "w").write("\n".join(L) + "\n")
json.dump({"fams": fams, "md5_ok": md5_ok, "n_inst": n_inst,
           "agg": {f: {k: agg(f, k) for k in ["single_total_ms", f"qps_{TOP}", "usd_per_1k", "load_s", "cold_total_ms", "round_cv_single"] + [f"qps_{c}" for c in CONC]} for f in fams},
           "ratios": ratios}, open(f"{RUN}/stats.json", "w"), indent=1)
open(f"{RUN}/stats.json", "a").write("\n")

# --- figures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

COL = {"Graviton": "#257de0", "Intel": "#f47230"}
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150})
os.makedirs(f"{RUN}/fig", exist_ok=True)
it = lambda f: runs[f][0]["instance_type"]


def legend_vendor(ax, outside=False):
    from matplotlib.patches import Patch
    vs = [v for v in COL if any(VENDOR(it(f)) == v for f in fams)]
    h = [Patch(color=COL[v], label=v) for v in vs]
    if outside:
        ax.legend(handles=h, frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    else:
        ax.legend(handles=h, frameon=False, loc="lower right", fontsize=9)


# Fig 1: cost per 1k queries (lower is better), grouped by family class
fig, ax = plt.subplots(figsize=(7.5, 4.2))
y = 0; ticks = []; xmax = max(agg(f, "usd_per_1k")["mean"] + agg(f, "usd_per_1k")["ci"] for f in fams)
for grp in (["r8g", "r8i", "r7i"], ["m9g", "m8g", "m8i", "m7i"]):
    for f in [g for g in grp if g in M]:
        a = agg(f, "usd_per_1k")
        ax.barh(y, a["mean"], xerr=a["ci"], color=COL[VENDOR(it(f))], height=0.62, error_kw={"ecolor": INK2, "lw": 1, "capsize": 3})
        ax.text(a["mean"] + a["ci"] + xmax * 0.012, y, f"${a['mean']:.3f}", va="center", color=INK, fontsize=9)
        ticks.append((y, it(f))); y += 1
    y += 0.7
ax.set_yticks([t[0] for t in ticks]); ax.set_yticklabels([t[1] for t in ticks]); ax.invert_yaxis()
ax.set_xlabel(f"USD per 1,000 queries at {TOP} clients (on-demand) — lower is better")
ax.grid(axis="x", color=GRID, lw=0.8); ax.set_axisbelow(True)
ax.set_title("StarRocks SSB SF100: cost per query (mean ± 95% CI, n=3 instances)", color=INK, fontsize=11, loc="left")
ax.set_xlim(0, xmax * 1.18); legend_vendor(ax, outside=True); fig.tight_layout(); fig.savefig(f"{RUN}/fig/cost_per_query.png"); plt.close(fig)

# Fig 2: QPS vs clients, small multiples by class
fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
for ax, grp, title in zip(axes, (["r8g", "r8i", "r7i"], ["m9g", "m8g", "m8i", "m7i"]), ("Memory optimized (128 GiB)", "General purpose (64 GiB)")):
    labels = []
    for f in [g for g in grp if g in M]:
        v = VENDOR(it(f)); ls = "-" if f in ("r8g", "m9g", "r8i", "m8i") else "--"
        ys = [agg(f, f"qps_{c}")["mean"] for c in CONC]
        ax.plot(CONC, ys, ls, color=COL[v], lw=2, marker="o", ms=5, markeredgecolor="white", markeredgewidth=1.5)
        labels.append([ys[-1], f])
    gap = 0.15  # min vertical gap between end labels, in QPS units
    labels.sort()
    for i in range(1, len(labels)):
        labels[i][0] = max(labels[i][0], labels[i - 1][0] + gap)
    for y_, f in labels:
        ax.annotate(f, (CONC[-1] + 1.2, y_), va="center", color=INK, fontsize=9)
    ax.set_xticks(CONC); ax.set_xlabel("concurrent clients"); ax.set_title(title, color=INK, fontsize=10, loc="left")
    ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True); ax.set_xlim(CONC[0] - 2, CONC[-1] + 7)
axes[0].set_ylabel("queries per second"); legend_vendor(axes[1], outside=True)
fig.suptitle("Throughput vs concurrency (mean of 3 instances × 3 rounds; dashed = older generation)", color=INK, fontsize=11, x=0.01, ha="left")
fig.tight_layout(); fig.savefig(f"{RUN}/fig/qps_scaling.png"); plt.close(fig)

# Fig 3: warm vs cold, sum of 13 queries
if all(agg(f, "cold_total_ms") for f in fams):
    fig, ax = plt.subplots(figsize=(8, 4.4)); w = 0.38
    for i, f in enumerate(fams):
        wa, ca = agg(f, "single_total_ms"), agg(f, "cold_total_ms")
        ax.bar(i - w / 2 - 0.01, wa["mean"] / 1000, w, color="#84b9f3", label="warm (data in memory)" if i == 0 else None)
        ax.bar(i + w / 2 + 0.01, ca["mean"] / 1000, w, color="#1b64be", label="cold (after restart + drop caches)" if i == 0 else None)
        ax.text(i + w / 2, ca["mean"] / 1000, f"{ca['mean'] / 1000:.0f}", ha="center", va="bottom", fontsize=8, color=INK)
    ax.set_xticks(range(len(fams))); ax.set_xticklabels([it(f) for f in fams], rotation=30, ha="right")
    ax.set_ylabel("seconds, sum of 13 SSB queries"); ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(0.0, -0.32), ncol=2)
    ax.set_title("Warm vs cold query time (mean of 3 instances)", color=INK, fontsize=11, loc="left")
    fig.tight_layout(); fig.savefig(f"{RUN}/fig/warm_cold.png"); plt.close(fig)
print("wrote", f"{RUN}/DATA.md", f"{RUN}/fig/")

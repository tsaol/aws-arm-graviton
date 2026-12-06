#!/usr/bin/env python3
"""Statistics + figures for the ClickHouse ClickBench run (several instance types and sizes, several instances, several rounds).

Usage: python3 report.py results/<run> [--prices results/<run>/prices.json]
Input : results/<run>/<type>-<rep>.json   (schema 2, written by bench.sh/summary.py)
Output: results/<run>/DATA.md, results/<run>/stats.json, results/<run>/fig/*.png
Stats : instance value = mean over its rounds; per type = mean, SD, 95% CI (t, n-1) across instances;
        ratios = ratio of type means with a bootstrap 95% CI (resample instances within each type, 20k draws, seed 42).
        "geomean speed" = geometric mean over the 43 queries of the per-query median-time ratio.
        Throughput and cost per query use the vCPU/2 client level: the highest level at which every query
        succeeded on every type (at 2 x vCPU clients some queries fail on the m types; see section 3).
Needs matplotlib (only for figures)."""
import glob, hashlib, json, math, os, random, re, statistics, sys

RUN = sys.argv[1]
PRICES = json.load(open(sys.argv[sys.argv.index("--prices") + 1] if "--prices" in sys.argv else f"{RUN}/prices.json"))
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
       15: 2.131, 20: 2.086, 30: 2.042}
t95 = lambda df: T95[max(k for k in T95 if k <= df)]
VENDOR = lambda t: {"g": "Graviton", "i": "Intel"}[t[2]]  # unknown vendor letter -> KeyError on purpose
CHIP = {"r8g": "AWS Graviton4", "m8g": "AWS Graviton4", "m9g": "AWS Graviton5",
        "r7i": "4th Gen Intel Xeon Scalable (Platinum 8488C)", "m7i": "4th Gen Intel Xeon Scalable (Platinum 8488C)",
        "r8i": "Intel Xeon 6 (6975P-C)", "m8i": "Intel Xeon 6 (6975P-C)"}
FAMS = ["r8g", "r8i", "r7i", "m9g", "m8g", "m8i", "m7i"]
SIZES = ["4xlarge", "8xlarge"]
ORDER = [f"{f}.{s}" for s in SIZES for f in FAMS]

runs = {}
for f in sorted(glob.glob(f"{RUN}/*-*.json")):
    d = json.load(open(f))
    if d.get("schema") == 2:
        runs.setdefault(d["instance_type"], []).append(d)
types = [t for t in ORDER if t in runs] + sorted(set(runs) - set(ORDER))
conc_of = lambda t: sorted(int(k) for k in runs[t][0]["rounds"][0]["conc"])
top = lambda t: str(conc_of(t)[-1])
vcpu = lambda t: runs[t][0]["nproc"]
cores = lambda t: vcpu(t) if VENDOR(t) == "Graviton" else vcpu(t) // 2


def inst_metrics(t, d):
    rs = d["rounds"]
    tot = [r["single_total_median_ms"] for r in rs]
    m = {"single_total_ms": statistics.mean(tot), "round_cv_single": statistics.pstdev(tot) / statistics.mean(tot),
         "load_s": d["load"]["load_s"], "cold_total_ms": d.get("cold_total_ms"),
         "q": {q: statistics.mean(r["single"][q]["median_ms"] for r in rs) for q in rs[0]["single"]}}
    for i, c in enumerate(conc_of(t)):
        for key, lvl in (("qps", c), ):
            m[f"qps_{c}"] = statistics.mean(r["conc"][str(c)]["qps"] for r in rs)
            m[f"p95_{c}"] = statistics.mean(r["conc"][str(c)]["p95_ms"] for r in rs)
            m[f"ok_{c}"] = sum(r["conc"][str(c)]["ok"] for r in rs) / max(1, sum(r["conc"][str(c)]["queries"] for r in rs))
        m[f"qps_lvl{i}"] = m[f"qps_{c}"]  # level 0/1/2 = N/2, N, 2N clients
    lo = str(conc_of(t)[0])
    m["qps_main"] = m[f"qps_{lo}"]; m["p95_main"] = m[f"p95_{lo}"]
    m["usd_per_1k"] = PRICES[t] / 3600 / m["qps_main"] * 1000
    return m


M = {t: [inst_metrics(t, d) for d in runs[t]] for t in types}


def agg(t, key):
    v = [m[key] for m in M[t] if m.get(key) is not None]
    if not v:
        return None
    mu = statistics.mean(v); sd = statistics.stdev(v) if len(v) > 1 else 0.0
    return {"mean": mu, "sd": sd, "ci": t95(len(v) - 1) * sd / len(v) ** 0.5 if len(v) > 1 else 0.0, "cv": sd / mu if mu else 0, "n": len(v)}


def boot(a_vals, b_vals, f, draws=20000):
    pt = f(a_vals, b_vals); rnd = random.Random(42); rs = []
    for _ in range(draws):
        rs.append(f([rnd.choice(a_vals) for _ in a_vals], [rnd.choice(b_vals) for _ in b_vals]))
    rs.sort()
    return pt, rs[int(.025 * draws)], rs[int(.975 * draws)]


def ratio(ta, tb, key, higher_better):
    """> 1 means ta is better than tb."""
    f = (lambda a, b: statistics.mean(a) / statistics.mean(b)) if higher_better else (lambda a, b: statistics.mean(b) / statistics.mean(a))
    return boot([m[key] for m in M[ta]], [m[key] for m in M[tb]], f)


QS = sorted(M[types[0]][0]["q"])
SHIFT = 10  # ms added to every time before the geometric mean (as in ClickBench), so very short queries do not dominate


def geo(ta, tb):
    def f(a, b):
        return math.exp(statistics.mean(math.log((statistics.mean(y["q"][q] for y in b) + SHIFT) / (statistics.mean(x["q"][q] for x in a) + SHIFT)) for q in QS))
    return boot(M[ta], M[tb], f, draws=4000)


# --- result check: identical md5 everywhere, or identical after normalising (sorted rows, numbers to 6 significant digits)
def norm(text):
    def num(tok):
        try:
            x = float(tok)
            return tok if re.fullmatch(r"-?\d+", tok) else f"{x:.6g}"
        except ValueError:
            return tok
    return "\n".join(sorted("\t".join(num(c) for c in line.split("\t")) for line in text.strip().splitlines()))


# Queries whose ORDER BY ... LIMIT cuts through rows with equal sort keys: which of the tied rows come back is not
# deterministic in ClickHouse (it changes between rounds on the same instance). For them, compare the sort-key column.
TIE_KEY = {"q31": 2, "q32": 2, "q33": 2, "q39": 1, "q40": 5, "q41": 2, "q42": 2}  # 0-based column of the ORDER BY count
TIE_NOKEY = {"q25"}  # ORDER BY EventTime LIMIT 10, the sort key is not in the output
def res(d, q):
    """Published JSON keeps only {"norm_md5", "keys"} per query (no result text); raw box output has the text."""
    v = d["results"][q]
    if isinstance(v, str):
        k = TIE_KEY.get(q)
        return {"norm_md5": hashlib.md5(norm(v).encode()).hexdigest(),
                "keys": [l.split("\t")[k] for l in v.strip().splitlines()] if k is not None else None}
    return v


exact, normed, ties, ties_nokey, differ = [], [], [], [], []
ALL = [d for t in types for d in runs[t]]
for q in QS:
    md5 = {r["single"][q]["md5"] for d in ALL for r in d["rounds"]}
    if len(md5) == 1:
        exact.append(q)
    elif len({res(d, q)["norm_md5"] for d in ALL}) == 1:
        normed.append(q)
    elif q in TIE_KEY and len({tuple(res(d, q)["keys"]) for d in ALL}) == 1:
        ties.append(q)
    elif q in TIE_NOKEY:
        ties_nokey.append(q)
    else:
        differ.append(q)
self_vary = sum(1 for d in ALL for q in QS if len({r["single"][q]["md5"] for r in d["rounds"]}) > 1)
n_inst = sum(len(runs[t]) for t in types)

fmt = lambda a, p=0: "—" if a is None else f"{a['mean']:,.{p}f} ± {a['ci']:,.{p}f}"
c = lambda r: f"{r[0]:.2f}×（{r[1]:.2f}–{r[2]:.2f}）"
L = [f"# 数据表：ClickHouse ClickBench {os.path.basename(RUN)}", "",
     f"- 实例数：{n_inst}（{len(types)} 种机型，每种 {'/'.join(sorted({str(len(runs[t])) for t in types}))} 台）；每台 {len(runs[types[0]][0]['rounds'])} 轮。",
     f"- 结果核对（{len(QS)} 条查询 × {n_inst} 台 × 每轮）：{len(exact)} 条 md5 完全一致；{len(normed)} 条行排序后一致"
     + (f"（{', '.join(normed)}）" if normed else "")
     + f"；{len(ties)} 条的 `ORDER BY ... LIMIT` 截断在排序键相同的并列行上（{', '.join(ties)}），排序键的值在所有实例上一致，返回哪几行并列行不固定"
     + f"（同一台实例的不同轮之间也会变化，共 {self_vary} 个实例×查询组合）"
     + (f"；{len(ties_nokey)} 条同样按并列的排序键截断，但排序键不在输出中，无法逐行核对（{', '.join(ties_nokey)}）" if ties_nokey else "")
     + f"；{len(differ)} 条不一致" + (f"（{', '.join(differ)}）" if differ else "") + "。",
     "- 表中 `a ± b` = 机型均值 ± 95% 置信区间半宽（t 分布，按实例计算）。", ""]
L += ["## 1. 机型", "", "| 机型 | 处理器 | vCPU | 物理核 | 内存 (GiB) | 按需 USD/h |", "| --- | --- | --- | --- | --- | --- |"]
for t in types:
    L.append(f"| {t} | {CHIP.get(t.split('.')[0], '')} | {vcpu(t)} | {cores(t)} | {runs[t][0]['mem_total_gib']:.0f} | {PRICES[t]:.4f} |")
L += ["", "## 2. 主要指标（吞吐和成本按 vCPU/2 个并发客户端计算）", "",
      "| 机型 | 43 条查询合计 (ms) | QPS @vCPU/2 | P95 (ms) | 每千次查询 USD | 导入 1 亿行 (s) | 冷数据 43 条合计 (ms) | 轮间 CV |",
      "| --- | --- | --- | --- | --- | --- | --- | --- |"]
for t in types:
    L.append(f"| {t} | {fmt(agg(t, 'single_total_ms'))} | {fmt(agg(t, 'qps_main'), 2)} | {fmt(agg(t, 'p95_main'))} | {fmt(agg(t, 'usd_per_1k'), 4)} | "
             f"{fmt(agg(t, 'load_s'), 1)} | {fmt(agg(t, 'cold_total_ms'))} | {agg(t, 'round_cv_single')['mean']:.1%} |")
okrate = lambda t, x: f"{agg(t, f'ok_{x}')['mean']:.1%}"
L += ["", "## 3. 并发扫描（并发 = vCPU/2、vCPU、2×vCPU；QPS 只计成功的查询）", "", "| 机型 | 并发档位 | QPS | 成功率 |", "| --- | --- | --- | --- |"]
for t in types:
    L.append(f"| {t} | {' / '.join(map(str, conc_of(t)))} | {' / '.join(fmt(agg(t, f'qps_{x}'), 2) for x in conc_of(t))} | "
             f"{' / '.join(okrate(t, x) for x in conc_of(t))} |")

PAIRS = [("r8g", "r7i"), ("r8g", "r8i"), ("m8g", "m7i"), ("m8g", "m8i"), ("m9g", "m7i"), ("m9g", "m8i"), ("m9g", "m8g"), ("r8g", "m8g")]
ratios = {}
L += ["", "## 4. 两两对比（比值 > 1 表示前者更好；括号内为 bootstrap 95% 置信区间）", "",
      "| 规格 | 对比 | 单查询速度（合计） | 单查询速度（几何平均） | QPS @vCPU/2 | 性价比 |", "| --- | --- | --- | --- | --- | --- |"]
for s in SIZES:
    for a, b in PAIRS:
        ta, tb = f"{a}.{s}", f"{b}.{s}"
        if ta in M and tb in M:
            r = {"speed": ratio(ta, tb, "single_total_ms", False), "geo_speed": geo(ta, tb),
                 "qps": ratio(ta, tb, "qps_main", True), "price_perf": ratio(ta, tb, "usd_per_1k", False),
                 "cold": ratio(ta, tb, "cold_total_ms", False), "load": ratio(ta, tb, "load_s", False)}
            ratios[f"{ta}/{tb}"] = r
            L.append(f"| {s} | {a} 对 {b} | {c(r['speed'])} | {c(r['geo_speed'])} | {c(r['qps'])} | {c(r['price_perf'])} |")
L += ["", "## 4b. 冷数据和导入（比值 > 1 表示前者更快）", "", "| 规格 | 对比 | 冷数据 43 条合计 | 导入 |", "| --- | --- | --- | --- |"]
for k, r in ratios.items():
    a, b = k.split("/")
    L.append(f"| {a.split('.')[1]} | {a.split('.')[0]} 对 {b.split('.')[0]} | {c(r['cold'])} | {c(r['load'])} |")
L += ["", "## 5. 规格扩展：8xlarge 对 4xlarge（同一机型家族）", "",
      "| 家族 | 单查询速度（合计） | QPS @vCPU/2 | 性价比 |", "| --- | --- | --- | --- |"]
for f in FAMS:
    ta, tb = f"{f}.8xlarge", f"{f}.4xlarge"
    if ta in M and tb in M:
        r = {"speed": ratio(ta, tb, "single_total_ms", False), "qps": ratio(ta, tb, "qps_main", True), "price_perf": ratio(ta, tb, "usd_per_1k", False)}
        ratios[f"{ta}/{tb}"] = r
        L.append(f"| {f} | {c(r['speed'])} | {c(r['qps'])} | {c(r['price_perf'])} |")
for s in SIZES:
    ts = [t for t in types if t.endswith(s)]
    if not ts:
        continue
    L += ["", f"## 6{'a' if s == SIZES[0] else 'b'}. 每条查询的热数据延迟中位数（{s}，ms，机型均值）", "", "| 查询 | " + " | ".join(t.split('.')[0] for t in ts) + " |", "| --- |" + " --- |" * len(ts)]
    for q in QS:
        L.append(f"| {q} | " + " | ".join(f"{statistics.mean(m['q'][q] for m in M[t]):.0f}" for t in ts) + " |")
L += ["", "## 7. 每台实例", "", "| 实例 | 43 条合计 (ms) | QPS @vCPU/2 | 导入 (s) | 冷数据 (ms) | 表大小 (GB) | 活动 part 数 | ClickHouse |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
for t in types:
    for i, (d, m) in enumerate(zip(runs[t], M[t]), 1):
        L.append(f"| {t} #{i} | {m['single_total_ms']:.0f} | {m['qps_main']:.2f} | {m['load_s']:.1f} | {m['cold_total_ms'] or '—'} | "
                 f"{d['load']['table_bytes'] / 1e9:.1f} | {d['load']['active_parts']} | {d['clickhouse']} |")
d0 = runs[types[0]][0]
L += ["", f"环境：AL2023 最新版（arm64 / x86_64 各一），内核 {d0['kernel']}，{d0['docker']}，ClickHouse {d0['clickhouse']}，ClickBench hits（{d0['load']['rows']:,} 行）。"]
open(f"{RUN}/DATA.md", "w").write("\n".join(L) + "\n")
keys = ["single_total_ms", "qps_main", "p95_main", "usd_per_1k", "load_s", "cold_total_ms", "round_cv_single", "qps_lvl0", "qps_lvl1", "qps_lvl2"]
json.dump({"types": types, "n_inst": n_inst, "check": {"exact": exact, "normalised": normed, "ties": ties, "ties_unverified": ties_nokey, "differ": differ, "self_vary": self_vary},
           "agg": {t: {k: agg(t, k) for k in keys} for t in types}, "ratios": ratios}, open(f"{RUN}/stats.json", "w"), indent=1)
open(f"{RUN}/stats.json", "a").write("\n")

# --- figures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

COL = {"Graviton": "#257de0", "Intel": "#f47230"}
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150})
os.makedirs(f"{RUN}/fig", exist_ok=True)
legend = [Patch(color=COL[v], label=v) for v in COL]

# Fig 1: cost per 1k queries, one panel per size
fig, axes = plt.subplots(1, 2, figsize=(10, 4.4), sharex=True)
xmax = max(agg(t, "usd_per_1k")["mean"] + agg(t, "usd_per_1k")["ci"] for t in types)
for ax, s in zip(axes, SIZES):
    y = 0; ticks = []
    for grp in (["r8g", "r8i", "r7i"], ["m9g", "m8g", "m8i", "m7i"]):
        for f in grp:
            t = f"{f}.{s}"
            if t not in M:
                continue
            a = agg(t, "usd_per_1k")
            ax.barh(y, a["mean"], xerr=a["ci"], color=COL[VENDOR(t)], height=0.62, error_kw={"ecolor": INK2, "lw": 1, "capsize": 3})
            ax.text(a["mean"] + a["ci"] + xmax * 0.015, y, f"${a['mean']:.4f}", va="center", color=INK, fontsize=8.5)
            ticks.append((y, t)); y += 1
        y += 0.7
    ax.set_yticks([q[0] for q in ticks]); ax.set_yticklabels([q[1] for q in ticks]); ax.invert_yaxis()
    ax.grid(axis="x", color=GRID, lw=0.8); ax.set_axisbelow(True); ax.set_xlim(0, xmax * 1.3)
    ax.set_title(s, color=INK, fontsize=10, loc="left"); ax.set_xlabel("USD per 1,000 queries (on-demand) — lower is better")
axes[1].legend(handles=legend, frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(1.0, 1.0))
fig.suptitle("ClickHouse ClickBench: cost per query at vCPU/2 clients (mean ± 95% CI, n=3 instances)", color=INK, fontsize=11, x=0.01, ha="left")
fig.tight_layout(); fig.savefig(f"{RUN}/fig/cost_per_query.png"); plt.close(fig)

# Fig 2: QPS vs clients, small multiples by size and class
fig, axes = plt.subplots(2, 2, figsize=(10, 7), sharey="row")
for row, s in enumerate(SIZES):
    for col, (grp, title) in enumerate(((["r8g", "r8i", "r7i"], "Memory optimized"), (["m9g", "m8g", "m8i", "m7i"], "General purpose"))):
        ax = axes[row][col]; labels = []
        for f in grp:
            t = f"{f}.{s}"
            if t not in M:
                continue
            xs = conc_of(t); ys = [agg(t, f"qps_{x}")["mean"] for x in xs]
            ax.plot(xs, ys, "-" if f in ("r8g", "m9g", "r8i", "m8i") else "--", color=COL[VENDOR(t)], lw=2, marker="o", ms=5, markeredgecolor="white", markeredgewidth=1.5)
            labels.append([ys[-1], f, xs[-1]])
        labels.sort()
        gap = (max(l[0] for l in labels) - min(l[0] for l in labels)) * 0.08 + 1e-9 if labels else 0
        for i in range(1, len(labels)):
            labels[i][0] = max(labels[i][0], labels[i - 1][0] + gap)
        for y_, f, x_ in labels:
            ax.annotate(f, (x_ * 1.04, y_), va="center", color=INK, fontsize=9)
        xs = conc_of(f"{grp[0]}.{s}") if f"{grp[0]}.{s}" in M else []
        ax.set_xticks(xs); ax.set_xlabel("concurrent clients"); ax.set_title(f"{title}, {s}", color=INK, fontsize=10, loc="left")
        ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
        if xs:
            ax.set_xlim(xs[0] * 0.8, xs[-1] * 1.25)
    axes[row][0].set_ylabel("queries per second")
axes[0][1].legend(handles=legend, frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(1.0, 1.0))
fig.suptitle("Throughput vs concurrency (mean of 3 instances × 3 rounds; dashed = older generation)", color=INK, fontsize=11, x=0.01, ha="left")
fig.tight_layout(); fig.savefig(f"{RUN}/fig/qps_scaling.png"); plt.close(fig)

# Fig 3: warm vs cold, sum of 43 queries
if all(agg(t, "cold_total_ms") for t in types):
    fig, ax = plt.subplots(figsize=(10, 4.6)); w = 0.38
    for i, t in enumerate(types):
        wa, ca = agg(t, "single_total_ms"), agg(t, "cold_total_ms")
        ax.bar(i - w / 2 - 0.01, wa["mean"] / 1000, w, color="#84b9f3", label="warm (data in memory)" if i == 0 else None)
        ax.bar(i + w / 2 + 0.01, ca["mean"] / 1000, w, color="#1b64be", label="cold (after restart + drop caches)" if i == 0 else None)
        ax.text(i + w / 2, ca["mean"] / 1000, f"{ca['mean'] / 1000:.0f}", ha="center", va="bottom", fontsize=8, color=INK)
    ax.set_xticks(range(len(types))); ax.set_xticklabels(types, rotation=35, ha="right")
    ax.set_ylabel("seconds, sum of 43 queries"); ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(0.0, -0.36), ncol=2)
    ax.set_title("Warm vs cold query time (mean of 3 instances)", color=INK, fontsize=11, loc="left")
    fig.tight_layout(); fig.savefig(f"{RUN}/fig/warm_cold.png"); plt.close(fig)
print("wrote", f"{RUN}/DATA.md", f"{RUN}/stats.json", f"{RUN}/fig/")


if "--strip-results" in sys.argv:  # rewrite the input JSON files IN PLACE without result text (for publishing; keep a copy of the raw files first, this cannot be undone)
    for f in sorted(glob.glob(f"{RUN}/*-*.json")):
        d = json.load(open(f))
        if d.get("schema") == 2 and any(isinstance(v, str) for v in d["results"].values()):
            d["results"] = {q: res(d, q) for q in d["results"]}
            json.dump(d, open(f, "w"), indent=1); open(f, "a").write("\n")
    print("stripped result text from", RUN)

#!/usr/bin/env python3
"""Tables for a PySpark test run on several machines.

Usage: python3 report.py results/<run>
Input : results/<run>/<type>-<rep>.json (summary.json written by bench.sh) and prices.json (on-demand USD/h)
        optional extra/*.json: run.sh outputs from other machines, used only for the result check
Output: results/<run>/DATA.md and stats.json
- Result check: every job's rounded digest (floats to 9 significant digits) must match on all machines;
  bit-for-bit digests are reported too, with the largest relative difference of any number.
- Time: wall time of each job (spark-submit start to exit, includes JVM start), mean and SD over the timed rounds.
- Cost of one full pass = sum of job times x hourly price. Ratios > 1 mean the first machine is better."""
import glob, json, math, os, statistics, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compare import max_rel  # noqa: E402

RUN = sys.argv[1]
PRICES = json.load(open(f"{RUN}/prices.json"))
boxes = [json.load(open(f)) for f in sorted(glob.glob(f"{RUN}/*-[0-9]*.json"))]
boxes = [b for b in boxes if b.get("workload") == "pyspark"]
boxes.sort(key=lambda b: (b["arch"] != "aarch64", b["instance_type"]))  # arm64 first
extra = []  # run.sh outputs of other machines (results/<run>/extra/*.json): used only for the result check
for f in sorted(glob.glob(f"{RUN}/extra/*.json")):
    e = json.load(open(f)); e["label"] = os.path.basename(f)[:-5]; extra.append(e)
checks = [(b["instance_type"], b["check"]) for b in boxes] + [(e["label"], e) for e in extra]
jobs = list(boxes[0]["check"]["jobs"])

L = [f"# 数据表：{os.path.basename(RUN)}", "",
     f"- 机器：{len(boxes)} 台计时（每台 {len(boxes[0]['rounds'])} 轮，规模 SCALE={boxes[0]['rounds'][0]['scale']:g}），"
     f"结果核对另用 SCALE={boxes[0]['check']['scale']:g}" + (f"，另加 {len(extra)} 份其他机器的核对结果" if extra else "") + "。",
     f"- 耗时为每个任务从 spark-submit 启动到退出的时间（含 JVM 启动，约 5 秒），`a ± b` 为 {len(boxes[0]['rounds'])} 轮的均值 ± 标准差。", "",
     "## 1. 机器", "", "| 机型 | 架构 | 处理器 | vCPU | Spark / Python / Java | 按需 USD/h |", "| --- | --- | --- | --- | --- | --- |"]
jver = lambda j: (j.split(chr(34)) + ['', '?'])[1]
for b in boxes:
    c = b["check"]
    L.append(f"| {b['instance_type']} | {b['arch']} | {b['cpu'].replace('BIOS Model name: ', '').replace('Model name: ', '') or '—'} | {b['nproc']} | "
             f"{c['spark']} / {c['python']} / {jver(c['java'])} | {PRICES[b['instance_type']]:.4f} |")

L += ["", "## 2. 结果核对", "", "| 任务 | 9 位有效数字一致 | 逐位一致 | 最大相对差异 |", "| --- | --- | --- | --- |"]
check_ok = True
for j in jobs:
    rs = [c["jobs"].get(j, {}) for _, c in checks]
    ok_rc = all(r.get("rc") == 0 and "exact" in r for r in rs)
    if not ok_rc:
        L.append(f"| {j} | **失败**（{', '.join(f'{n}: rc {r.get(chr(114) + chr(99))}' for (n, _), r in zip(checks, rs))}） | — | — |"); check_ok = False; continue
    key = "round" if "round" in rs[0] else "exact"
    same = len({r[key] for r in rs}) == 1
    exact = len({r["exact"] for r in rs}) == 1
    rel = max((max_rel(rs[0]["result"], r["result"])[0] for r in rs[1:]), default=0.0) if "result" in rs[0] else None
    check_ok &= same
    L.append(f"| {j} | {'是' if same else '**否**'} | {'是' if exact else '否'} | {'—' if rel is None else ('0' if rel == 0 else f'{rel:.1e}')} |")
L.append(f"\n核对的机器：{', '.join(n for n, _ in checks)}。")

T = {}
for b in boxes:
    t = b["instance_type"]
    T[t] = {j: [r["jobs"][j]["secs"] for r in b["rounds"] if r["jobs"][j]["rc"] == 0] for j in jobs}
    # rounds with a failed job are left out of the total (their time would not be comparable)
    T[t]["__total"] = [sum(r["jobs"][j]["secs"] for j in jobs) for r in b["rounds"] if all(r["jobs"][j]["rc"] == 0 for j in jobs)]
    T[t]["__failed"] = sum(r["jobs"][j]["rc"] != 0 for r in b["rounds"] for j in jobs)
ms = lambda v: f"{statistics.mean(v):.1f} ± {statistics.stdev(v) if len(v) > 1 else 0:.1f}" if v else "失败"
types = [b["instance_type"] for b in boxes]
L += ["", "## 3. 耗时 (s)", "", "| 任务 | " + " | ".join(types) + " |", "| --- |" + " --- |" * len(types)]
for j in jobs + ["__total"]:
    L.append(f"| {'合计' if j == '__total' else j} | " + " | ".join(ms(T[t][j]) for t in types) + " |")
L.append("\n失败次数：" + "，".join(f"{t} {T[t]['__failed']}" for t in types) + "。有失败任务的轮次不计入合计。")

arch = {b["instance_type"]: b["arch"] for b in boxes}
arm = [t for t in types if arch[t] == "aarch64"]; x86 = [t for t in types if arch[t] != "aarch64"]
ratios = {}
L += ["", "## 4. 对比（比值 > 1 表示前者更好）", "", "| 对比 | 合计耗时比（速度） | 每轮成本比（性价比） | 每轮成本变化 | 逐任务速度比范围 |", "| --- | --- | --- | --- | --- |"]
for a in arm:
    for x in x86:
        if not T[a]["__total"] or not T[x]["__total"]:
            L.append(f"| {a} 对 {x} | 无完整轮次 | — | — | — |"); continue
        sp = statistics.mean(T[x]["__total"]) / statistics.mean(T[a]["__total"])
        pp = sp * PRICES[x] / PRICES[a]
        per = [statistics.mean(T[x][j]) / statistics.mean(T[a][j]) for j in jobs if T[x][j] and T[a][j]]
        ratios[f"{a}/{x}"] = {"speed": sp, "price_perf": pp, "per_job": dict(zip(jobs, per))}
        L.append(f"| {a} 对 {x} | {sp:.2f}× | {pp:.2f}× | {1 / pp - 1:+.0%} | {min(per):.2f}–{max(per):.2f}× |")
L += ["", "## 5. 每轮成本（USD，按需价 × 合计耗时）", "", "| 机型 | 每轮成本 |", "| --- | --- |"]
for t in types:
    L.append(f"| {t} | {statistics.mean(T[t]['__total']) * PRICES[t] / 3600:.4f} |")
open(f"{RUN}/DATA.md", "w").write("\n".join(L) + "\n")
json.dump({"check_ok": check_ok, "machines": [n for n, _ in checks], "times": T, "ratios": ratios},
          open(f"{RUN}/stats.json", "w"), indent=1, sort_keys=True)
open(f"{RUN}/stats.json", "a").write("\n")
print("wrote", f"{RUN}/DATA.md", "check_ok", check_ok)

# --- figures (matplotlib only here, so the tables above work without it)
try:
    import matplotlib  # noqa: E402
except ImportError:
    print("matplotlib not installed, figures skipped"); sys.exit(0)
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# Colour per machine, fixed by family (validated for colour-vision deficiency on white):
# Graviton blue; the newer Intel orange, the older Intel dark brown.
COL = {"m8g": "#257de0", "m8i": "#e8620f", "m7i": "#9c3d06"}
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150})
os.makedirs(f"{RUN}/fig", exist_ok=True)
own = [j for j in jobs if not j.startswith("example:")]
exs = [j for j in jobs if j.startswith("example:")]
fam = lambda t: t.split(".")[0]
col = lambda t: COL.get(fam(t), "#888888")
mean = lambda v: statistics.mean(v) if v else float("nan")
sd = lambda v: statistics.stdev(v) if len(v) > 1 else 0.0


def total(t, js):  # per-round sums over a job group, rounds with a failure left out
    return [sum(r["jobs"][j]["secs"] for j in js) for r in next(b for b in boxes if b["instance_type"] == t)["rounds"]
            if all(r["jobs"][j]["rc"] == 0 for j in js)]


labels = own + ["6 Spark examples (sum)"]
ORDER = ["m8g", "m8i", "m7i"]
ftypes = sorted(types, key=lambda t: ORDER.index(fam(t)) if fam(t) in ORDER else 9)
vals = {t: [T[t][j] for j in own] + [total(t, exs)] for t in ftypes}

# Fig 1: wall time per job, grouped horizontal bars (lower is better)
fig, ax = plt.subplots(figsize=(8, 5.6)); h = 0.26
for k, t in enumerate(ftypes):
    ys = [i + (k - (len(ftypes) - 1) / 2) * h for i in range(len(labels))]
    ms_ = [mean(v) for v in vals[t]]
    sds = [sd(v) for v in vals[t]]
    ax.barh(ys, ms_, height=h - 0.03, xerr=sds, color=col(t), label=t,
            error_kw={"ecolor": INK2, "lw": 0.8, "capsize": 2})
    for y, m, e in zip(ys, ms_, sds):
        if math.isnan(m):
            continue
        ax.text(m + e + 0.8, y, f"{m:.0f}", va="center", fontsize=7.5, color=INK)
ax.set_yticks(range(len(labels))); ax.set_yticklabels(labels); ax.invert_yaxis()
ax.set_xlabel(f"seconds per job, SCALE={boxes[0]['rounds'][0]['scale']:g} (mean ± SD of {len(boxes[0]['rounds'])} rounds) — lower is better")
ax.grid(axis="x", color=GRID, lw=0.8); ax.set_axisbelow(True)
ax.set_title("PySpark jobs: wall time on 8 vCPU machines (includes ~5 s Spark start-up)", color=INK, fontsize=11, loc="left")
ax.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=len(ftypes))
fig.tight_layout(); fig.savefig(f"{RUN}/fig/time_by_job.png"); plt.close(fig)

# Fig 2: cost change of the arm64 machine against each x86 machine (negative = arm64 cheaper)
if arm and x86:
    a = arm[0]
    glabels = own + ["5 compute jobs (sum)", "6 Spark examples (sum)"]
    def per(t, j):
        return mean(T[t][j]) if j in T[t] else mean(total(t, own if j.startswith("5 ") else exs))
    fig, ax = plt.subplots(figsize=(8, 5.6)); h = 0.36
    x86f = [t for t in ftypes if t in x86]
    for k, x in enumerate(x86f):
        ch = [(per(a, j) * PRICES[a]) / (per(x, j) * PRICES[x]) - 1 for j in glabels]
        ys = [i + (k - (len(x86f) - 1) / 2) * h for i in range(len(glabels))]
        ax.barh(ys, [c * 100 for c in ch], height=h - 0.04, color=col(x), label=f"{a} vs {x}")
        for y, c in zip(ys, ch):
            if math.isnan(c):
                continue
            ax.text(c * 100 + (1 if c >= 0 else -1), y, (f"{c:+.0%}" if round(c * 100) != 0 else "0%"), va="center", ha="left" if c >= 0 else "right", fontsize=7.5, color=INK)
    ax.axvline(0, color=INK2, lw=1)
    ax.set_yticks(range(len(glabels))); ax.set_yticklabels(glabels); ax.invert_yaxis()
    lo = min(ax.get_xlim()[0], -45); ax.set_xlim(lo - 8, max(ax.get_xlim()[1], 25) + 8)
    ax.set_xlabel("cost per run of the job, on-demand price × time (%) — negative: Graviton is cheaper")
    ax.grid(axis="x", color=GRID, lw=0.8); ax.set_axisbelow(True)
    ax.set_title(f"{a} (Graviton4) cost per job compared with Intel", color=INK, fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=len(x86f))
    fig.tight_layout(); fig.savefig(f"{RUN}/fig/cost_change.png"); plt.close(fig)
print("wrote", f"{RUN}/fig/")

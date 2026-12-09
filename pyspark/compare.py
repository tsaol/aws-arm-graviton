#!/usr/bin/env python3
"""Compare the run.sh results of two machines (usually x86_64 and arm64).

Usage: compare.py <a.json> <b.json> [--md]
For every job: did both succeed, are the results equal after rounding floats to 9 significant digits,
are they bit-for-bit equal, and the largest relative difference of any number in the result.
Times are printed too, but only mean something if both runs used real hardware of the same size.
Exit code 1 if any job failed or any rounded result differs."""
import json, sys


def nums(v, path=""):
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return
    if isinstance(v, (int, float)):
        yield path, v
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from nums(x, f"{path}[{i}]")
    elif isinstance(v, dict):
        for k in sorted(v):
            yield from nums(v[k], f"{path}.{k}")


def max_rel(a, b):
    da, db = dict(nums(a)), dict(nums(b))
    if da.keys() != db.keys():
        return float("inf"), "structure differs"
    worst, where = 0.0, ""
    for k in da:
        x, y = da[k], db[k]
        r = abs(x - y) / max(abs(x), abs(y)) if x != y else 0.0
        if r > worst:
            worst, where = r, k
    return worst, where


def main():
    A, B = (json.load(open(p)) for p in sys.argv[1:3])
    md = "--md" in sys.argv
    print(f"A: {A['arch']} {A.get('cpu','')}  B: {B['arch']} {B.get('cpu','')}  scale A={A['scale']} B={B['scale']}")
    for k in ("spark", "python", "java", "libs"):
        if A.get(k) != B.get(k):
            print(f"WARNING: {k} differs: {A.get(k)} vs {B.get(k)}")
    rows, bad = [], 0
    for name in A["jobs"]:
        a, b = A["jobs"][name], B["jobs"].get(name, {"rc": "missing"})
        ok = a["rc"] == 0 and b["rc"] == 0 and "exact" in a and "exact" in b  # no "exact": no RESULT line
        if not ok:
            rows.append((name, f"rc {a['rc']}/{b['rc']}", "—", "—", "—")); bad += 1; continue
        exact = a["exact"] == b["exact"]
        if "round" in a and "round" in b:
            same = a["round"] == b["round"]
            rel, where = max_rel(a["result"], b["result"])
            rels = "0" if rel == 0 else f"{rel:.1e} ({where})"
        else:  # examples: sorted stdout lines
            same, rels = exact, "—"
        bad += not same
        rows.append((name, "ok" if same else "DIFFERENT", "yes" if exact else "no", rels, f"{a['secs']:.1f} / {b['secs']:.1f}"))
    hdr = ("job", "result (9 sig. digits)", "bit-for-bit", "max relative diff", "seconds A / B")
    if md:
        print("\n| " + " | ".join(hdr) + " |\n|" + " --- |" * len(hdr))
        for r in rows:
            print("| " + " | ".join(r) + " |")
    else:
        for r in [hdr] + rows:
            print(f"{r[0]:40s} {r[1]:24s} {r[2]:12s} {r[3]:40s} {r[4]}")
    print(f"\n{len(rows)} jobs, {bad} failed or different")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

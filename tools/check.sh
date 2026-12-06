#!/bin/bash
# Repo self-check: environment identifiers, script syntax, local links, and that every
# results/<run>/stats.json can be regenerated from the raw JSON. Run before every commit; CI runs it too.
set -uo pipefail
cd "$(dirname "$0")/.."
fail=0; bad() { echo "FAIL: $*"; fail=1; }
FILES=$(git ls-files)

# 1. environment identifiers must not be published (methodology §8)
PAT='subnet-[0-9a-f]{8,}|sg-[0-9a-f]{8,}|vpc-[0-9a-f]{8,}|i-[0-9a-f]{17}|ami-[0-9a-f]{8,}|arn:aws:[a-z0-9-]+:[a-z0-9-]*:[0-9]{12}|AKIA[0-9A-Z]{16}|\b(10|192\.168|172\.(1[6-9]|2[0-9]|3[01]))\.[0-9]+\.[0-9]+(\.[0-9]+)?\b|\b[a-z]{2}-(north|south|east|west|central|northeast|southeast)-[0-9]\b'
hits=$(git grep -nIE "$PAT" -- . ':!tools/check.sh' | grep -vE '"(md5|sd|ci|cv|mean)"' || true)
[ -z "$hits" ] || bad "environment identifiers found:
$hits"
if command -v gitleaks >/dev/null; then gitleaks detect --source . --no-banner --redact -l warn || bad "gitleaks"; else echo "skip: gitleaks not installed"; fi

# 2. syntax
for f in $(echo "$FILES" | grep '\.sh$'); do bash -n "$f" || bad "bash -n $f"; done
for f in $(echo "$FILES" | grep '\.py$'); do python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$f" || bad "python syntax $f"; done

# 3. local Markdown links
python3 - <<'PY' || fail=1
import os, re, subprocess, sys
bad = 0
for f in subprocess.check_output(["git", "ls-files", "*.md"]).decode().split():
    for t in re.findall(r"\]\(([^)#\s]+)", open(f).read()):
        if not t.startswith(("http://", "https://", "mailto:")) and not os.path.exists(os.path.join(os.path.dirname(f), t)):
            print(f"FAIL: broken link {f} -> {t}"); bad = 1
sys.exit(bad)
PY

# 4. reproducibility: stats.json from raw JSON (needs matplotlib; skipped if missing)
if python3 -c "import matplotlib" 2>/dev/null; then
  for s in $(echo "$FILES" | grep '/results/[^/]*/stats.json$'); do
    run=$(dirname "$s"); wl=${run%%/results/*}; tmp=$(mktemp -d)
    cp "$run"/*.json "$tmp"/ && rm -f "$tmp/stats.json"
    python3 "$wl/report.py" "$tmp" >/dev/null || { bad "report.py $run"; rm -rf "$tmp"; continue; }
    python3 - "$s" "$tmp/stats.json" <<'PY' || bad "stats differ: $run"
import json, math, sys
def eq(a, b):
    if isinstance(a, dict): return a.keys() == b.keys() and all(eq(a[k], b[k]) for k in a)
    if isinstance(a, list): return len(a) == len(b) and all(map(eq, a, b))
    if isinstance(a, float): return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    return a == b
sys.exit(0 if eq(json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))) else 1)
PY
    rm -rf "$tmp"
  done
else echo "skip: reproducibility (pip install matplotlib)"; fi

[ $fail = 0 ] && echo "check: all passed"; exit $fail

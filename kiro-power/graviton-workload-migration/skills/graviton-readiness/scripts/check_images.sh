#!/bin/bash
# Print the platforms of container images. Usage: check_images.sh image[:tag] ...
# Uses `docker manifest inspect -v` (no pull). Exit 1 if any image has no linux/arm64 or cannot be read.
set -uo pipefail
[ $# -gt 0 ] || { echo "usage: check_images.sh image[:tag] ..." >&2; exit 1; }
command -v docker >/dev/null || { echo "needs docker (or use the Arm MCP Server image check)" >&2; exit 2; }
rc=0
for img in "$@"; do
  j=$(docker manifest inspect -v "$img" 2>/dev/null)
  [ -n "$j" ] || { echo "$img: NOT FOUND (name, tag or registry login)"; rc=1; continue; }
  plats=$(printf '%s' "$j" | python3 -c '
import json, sys
d = json.load(sys.stdin)
d = d if isinstance(d, list) else [d]
p = {x["Descriptor"]["platform"]["os"] + "/" + x["Descriptor"]["platform"]["architecture"]
     for x in d if x.get("Descriptor", {}).get("platform", {}).get("architecture") not in (None, "unknown")}
print(" ".join(sorted(p)))')
  case " $plats " in *" linux/arm64 "*) s="arm64 READY";; *) s="NO arm64"; rc=1;; esac
  echo "$img: $s  [$plats]"
done
exit $rc

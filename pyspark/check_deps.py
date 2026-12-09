#!/usr/bin/env python3
"""Find dependencies of a PySpark job that will not run on arm64 (Graviton).

  check_deps.py requirements <requirements.txt> [--python 3.10] [--glibc 2.34]
      For each pinned package, ask pip whether a ready-made wheel exists for x86_64 and for aarch64.
      Needs pip and network access to the package index. Nothing is installed.
  check_deps.py scan <path> [<path> ...]
      Look inside jars, wheels, zips and plain directories for native libraries (.so) and read the ELF header
      of each one. Reports archives that ship an x86_64 library but no aarch64 one.

Exit code 1 if anything needs attention. Stdlib only."""
import argparse, io, os, re, struct, subprocess, sys, tempfile, zipfile

EM = {62: "x86_64", 183: "aarch64", 3: "x86", 40: "arm", 21: "ppc64", 22: "s390", 243: "riscv"}
# Known x86-only libraries and what they mean for Spark (from the Spark docs and the library projects)
KNOWN = {"libjansi": "terminal handling of the interactive shells; spark-shell works on arm64 without it, no action needed",
         "libleveldbjni": "loaded when spark.shuffle.service.db.backend=LEVELDB (Spark 3.x default for the external "
                          "shuffle service); set it to ROCKSDB on arm64"}
NATIVE = re.compile(r"(\.so(\.[0-9.]+)?|\.dylib|\.jnilib|\.dll)$")


def elf_arch(head):
    """Machine of an ELF file from its first 20 bytes, or None if it is not ELF (e.g. macOS / Windows)."""
    if len(head) < 20 or head[:4] != b"\x7fELF":
        return None
    return EM.get(struct.unpack("<H" if head[5] == 1 else ">H", head[18:20])[0], "other")


MAX_NESTED_BYTES = 512 * 1024 * 1024  # nested archives larger than this are not opened


def scan_zip(z, label, out, depth=0):
    archs = {}
    for n in z.namelist():
        if NATIVE.search(n):
            a = elf_arch(z.open(n).read(20))
            if a:
                archs.setdefault(a, []).append(n)
        elif n.endswith((".jar", ".whl", ".zip")):  # nested (fat jars, wheels in zips)
            if depth >= 3:
                print(f"skip    {label}!{n}: nested more than 3 levels deep, not scanned")
                continue
            if z.getinfo(n).file_size > MAX_NESTED_BYTES:
                print(f"skip    {label}!{n}: nested archive larger than {MAX_NESTED_BYTES >> 20} MB")
                continue
            scan_zip(zipfile.ZipFile(io.BytesIO(z.read(n))), f"{label}!{n}", out, depth + 1)
    if archs:
        out.append((label, archs))


def cmd_scan(paths):
    found = []
    for p in paths:
        for root, _, files in os.walk(p) if os.path.isdir(p) else [(os.path.dirname(p) or ".", [], [os.path.basename(p)])]:
            loose = {}
            for f in files:
                fp = os.path.join(root, f)
                if f.endswith((".jar", ".whl", ".zip")) and zipfile.is_zipfile(fp):
                    scan_zip(zipfile.ZipFile(fp), fp, found)
                elif NATIVE.search(f) and os.path.isfile(fp):
                    a = elf_arch(open(fp, "rb").read(20))
                    if a:
                        loose.setdefault(a, []).append(f)
            if loose:
                found.append((root + "/", loose))
    bad, labels = 0, {l for l, _ in found}
    for label, archs in found:
        note = ""
        sib = [re.sub(r"x86[_-]64|amd64", a, label) for a in ("aarch_64", "aarch64", "arm64")]
        if "aarch64" in archs:
            state = "ok     "
        elif "x86_64" in archs and any(x != label and x in labels for x in sib):
            state, note = "ok     ", "  (per-architecture package; the aarch64 one is present)"
        elif "x86_64" in archs:
            hit = [v for k, v in KNOWN.items() if any(k in n for n in archs["x86_64"])]
            state, note = ("note   ", "  -> " + hit[0]) if hit else ("PROBLEM", "")
            bad += state == "PROBLEM"
        else:
            state = "check  "
        print(f"{state} {label}: " + ", ".join(f"{a} ×{len(v)}" for a, v in sorted(archs.items())) + note)
        if state in ("PROBLEM", "note   "):
            for n in archs["x86_64"][:3]:
                print(f"          x86_64 only: {n}")
    print(f"\n{len(found)} archive(s)/folder(s) with Linux native code; {bad} PROBLEM (x86_64 only, impact unknown).")
    return bad


def wheel_exists(pkg, arch, py, glibc):
    tags = [f"--platform=manylinux_2_{v}_{arch}" for v in range(glibc, 4, -1)] + [f"--platform=manylinux2014_{arch}"]
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:",
                            *tags, f"--python-version={py}", "--implementation=cp", "-d", d, pkg],
                           capture_output=True, text=True)
        return r.returncode == 0


def cmd_requirements(path, py, glibc):
    bad = 0
    for line in open(path):
        pkg = line.split("#")[0].strip()
        if not pkg or pkg.startswith("-"):
            continue
        x, a = wheel_exists(pkg, "x86_64", py, glibc), wheel_exists(pkg, "aarch64", py, glibc)
        if a:
            state, note = "ok     ", "aarch64 wheel available"
        elif x:
            state, note = "PROBLEM", "x86_64 wheel only: upgrade to a version with an aarch64 wheel, or build it on arm64"
            bad += 1
        else:
            state, note = "check  ", "no wheel for either architecture (pure source package, or not for this Python)"
        print(f"{state} {pkg:32s} {note}")
    print(f"\nPython {py}, glibc 2.{glibc}: {bad} package(s) have an x86_64 wheel but no aarch64 wheel.")
    return bad


ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
sub = ap.add_subparsers(dest="cmd", required=True)
r = sub.add_parser("requirements"); r.add_argument("file")
r.add_argument("--python", default="3.10"); r.add_argument("--glibc", type=lambda s: int(s.split(".")[1]), default="2.34")
s = sub.add_parser("scan"); s.add_argument("paths", nargs="+")
a = ap.parse_args()
sys.exit(1 if (cmd_requirements(a.file, a.python, a.glibc) if a.cmd == "requirements" else cmd_scan(a.paths)) else 0)

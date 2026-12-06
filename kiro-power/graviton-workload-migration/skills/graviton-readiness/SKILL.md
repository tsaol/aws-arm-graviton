---
name: graviton-readiness
description: Check whether a workload can run on AWS Graviton (arm64) before any test - container images, OS packages, language runtimes and source code. Use when the user asks "can X run on Graviton", "is this image arm64", or starts a Graviton migration.
---

# Graviton readiness check

Goal: a short table of every component with "arm64 ready / needs work / blocker" and the evidence for each line.

## 1. List the components

Ask for (or find in the repository): container images and tags, Helm charts, OS packages, language and runtime versions (Java, Python, Go, Node.js, .NET, C/C++), native libraries, agents (monitoring, security), and anything downloaded at build time.

## 2. Container images

For every image, run `scripts/check_images.sh <image:tag> ...` from this skill's folder. It works with public images and with any registry that Docker is logged in to. It prints the platforms in the image manifest. An image is ready only if `linux/arm64` is listed **for the exact tag in use**.

The Arm MCP Server tools give a second opinion: `check_image` (Docker Hub images only; other registries such as `mcr.microsoft.com` return 401) and `skopeo` (any registry, raw manifest).

## 3. Source code

- The Arm MCP Server tool `migrate_ease_scan` scans the workspace mounted at `/workspace`. You must set `ARM_MCP_WORKSPACE` to the absolute path of the code folder before you start Kiro; if it is not set, the MCP server does not start correctly. Call the tool once per language with `scanner` = `cpp`, `python`, `go`, `js` or `java`, or pass `git_repo` to scan a remote repository. Report each finding with file and line.
- `knowledge_base_search` answers questions such as "is library X available for arm64" or "what is the Arm equivalent of intrinsic Y". Quote the source it returns.
- Java: for a larger code base, suggest AWS Transform custom (the Java x86 to Graviton transformation). Run it on an arm64 machine so that it can build and test the code; on x86 it only analyzes the code.
- Look for: x86 intrinsics (`immintrin.h`, `__m256`), inline assembly, `-march=x86-64` / `-mavx` build flags, prebuilt `.so` / `.jar` files with native code, and hard-coded `amd64` / `x86_64` in Dockerfiles and CI.

## 4. Answer

- Give the table. For every line: if you could not check it, write "not verified". Do not guess.
- Then give the next step:
  - All ready → go to `graviton-ab-test`.
  - Needs work → list the changes (multi-arch build with `docker buildx build --platform linux/amd64,linux/arm64`, newer library versions, build flags).
  - Blocker → say what is missing and whether a newer version or an alternative exists.

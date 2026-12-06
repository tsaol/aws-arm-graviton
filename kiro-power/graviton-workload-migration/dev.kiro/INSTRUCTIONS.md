# Graviton workload migration

Use this power when someone wants to move a workload (database, analytics engine, service) from x86 to AWS Graviton, or wants to know whether Graviton is faster or cheaper for it.

Work in three steps. Finish each step before you start the next one:

1. **Readiness** (skill `graviton-readiness`): check that the container images, packages and code are available for arm64. Use the Arm MCP Server (`arm-mcp`) and `skills/graviton-readiness/scripts/check_images.sh`.
2. **A/B test** (skill `graviton-ab-test`): run the same benchmark on Graviton and x86 instances with the scripts from https://github.com/tsaol/aws-arm-graviton (`common/launch.sh`, `common/fleet.py`).
3. **Report** (skill `graviton-report`): statistics, cost per query, recommendations and limits, using the report structure from that repository.

The rules for every step are in `steering/graviton-test-rules.md`. Before you launch EC2 instances or spend money, tell the user how many instances, which instance types and the estimated cost in USD. Then wait for an explicit OK.

The method documents in the repository (`docs/methodology.md`, `docs/new-workload.md`) are written in Chinese; the rules in this power are the English summary of them.

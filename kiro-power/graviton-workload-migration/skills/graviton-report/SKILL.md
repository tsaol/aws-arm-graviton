---
name: graviton-report
description: Write the report of a Graviton vs x86 A/B test - statistics with confidence intervals, cost per query, result checks, recommendations and limits - using the report structure from github.com/tsaol/aws-arm-graviton. Use when test results are in <workload>/results/<date>/ and the user wants conclusions or a customer-facing report.
---

# Graviton test report

## 1. Numbers first

Install the Python packages (`pip install -r <workload>/requirements.txt`), then run `python3 <workload>/report.py <workload>/results/<date>`. It writes `DATA.md`, `stats.json` and `fig/`. Every number in the report must come from these files. Never type a number that the script did not produce.

Check before you write:
- Result checksums: are they identical on all instances? If not, explain each difference (ties in `ORDER BY ... LIMIT`, last digits of floating-point sums) or stop.
- Spread: report the coefficient of variation (CV) between rounds and between instances for each type. If one instance of a type is much slower than the others, explain this in one sentence.
- Ratios: give each ratio with its bootstrap 95% CI. If the CI contains 1.00, write "no significant difference".

## 2. Structure

Use these sections (see `docs/new-workload.md` section 3, in Chinese, and `starrocks/REPORT.md` as an example):

1. Summary: 3–5 conclusions, each with a ratio and its CI, then one recommendation
2. Terms and metrics
3. Instances: vCPU, physical cores × threads per core, memory, price and price date
4. Workload: tables, rows, queries
5. Method: only what differs from `docs/methodology.md`
6. Results
7. Recommendations
8. Limits
9. How to reproduce
10. Appendix: DDL and queries

## 3. Writing

- Use formal report language, not colloquial words. State facts with numbers. Mark guesses as guesses ("we assume", "not verified").
- Give a reason for a result only when the data supports it (for example: memory too small, so warm times are close to cold times).
- Always include a Limits section. It must state at least: single node or cluster, default settings only, On-Demand prices only, all tests on one day, and only the tested sizes.

## 4. Before publishing

- Run `tools/check.sh`. It checks that there are no account, VPC, subnet, security group or instance IDs and no IP addresses, that links work, and that the numbers reproduce.
- Do not include internal incidents of the test itself (capacity errors, reboots of test instances) or customer names in a public report.
- Add the workload and its main result to the root `README.md` table.

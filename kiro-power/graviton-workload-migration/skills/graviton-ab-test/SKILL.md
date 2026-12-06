---
name: graviton-ab-test
description: Run a repeatable A/B performance and cost test of a workload on AWS Graviton vs x86 EC2 instances (several instances per type, several rounds), using the scripts from github.com/tsaol/aws-arm-graviton. Use after the readiness check, or when the user asks "is Graviton faster / cheaper for X".
---

# Graviton vs x86 A/B test

Scripts: https://github.com/tsaol/aws-arm-graviton (Apache-2.0). Clone it first. Workloads with ready scripts: `starrocks/` (SSB SF100) and `clickhouse/` (ClickBench). For a new workload, follow `docs/new-workload.md` (in Chinese; the directory layout and the `bench.sh` contract are in its sections 1 and 2).

## 1. Agree on the test with the user (before any AWS call that costs money)

- **Instance types**: the same vCPU count for all types in one comparison. Usually: the customer's current x86 type, the newest x86 type of the same instance family (for example m, r or c), and the Graviton types of that family, for example `r7i / r8i / r8g` or `m7i / m8i / m8g / m9g`. Optionally, test a second size (for example 4xlarge and 8xlarge) to see how results scale; compare types only within the same size.
- **Repetitions**: 3 instances per type, 3 rounds each (the default of the scripts).
- **Cost estimate**: instances × hours × On-Demand price, plus EBS. One test takes about 1 hour per instance (StarRocks 35–45 minutes, ClickHouse about 60 minutes). Tell the user the estimated cost in USD and wait for an explicit OK.
- **Ask the user for these account settings**: `AWS_REGION`, a private `SUBNET_ID` with outbound internet access (NAT), a security group `SG_ID` with no inbound rules, and an instance profile `PROFILE` whose role has only the `AmazonSSMManagedInstanceCore` policy. Never open port 22.

## 2. Check before launching

```bash
cd aws-arm-graviton
tools/check.sh                                   # repository self-check
PRINT_USERDATA=1 <workload>/launch.sh m8g.4xlarge | bash -n && echo ok
DRY_RUN=1 <workload>/launch.sh m8g.4xlarge       # "dry run OK" = parameters and permissions are fine, nothing is created
```

Run `DRY_RUN=1` for every instance type. It also shows if a type is not offered in the subnet's Availability Zone.

## 3. Run the fleet

```bash
export AWS_REGION=... SUBNET_ID=... SG_ID=... PROFILE=...
nohup python3 common/fleet.py --workload clickhouse --id chbench \
  --types r8g.4xlarge,r8i.4xlarge,r7i.4xlarge --reps 3 --out clickhouse/results/$(date +%F) > fleet.log 2>&1 &
```

`fleet.py` launches every instance (it waits and retries on quota or capacity errors), watches progress over SSM, saves each `res/summary.json` as `<type>-<rep>.json`, and terminates the instance. An instance whose test stopped without a result is marked PROBLEM and left running: read its `/root/<id>/progress.log` and `run.out` through SSM, then terminate it yourself. As a safety net, instances stop themselves 10 hours after each boot (EBS is billed until the instance is terminated).

## 4. When the fleet is finished

- Check that no test instance is left: `aws ec2 describe-instances --filters Name=tag:purpose,Values=<id>-temp Name=instance-state-name,Values=pending,running,stopped` (`<id>` is the `--id` value given to `fleet.py`, for example `chbench`).
- Save the On-Demand prices of the tested types to `<workload>/results/<date>/prices.json`, and write the Region and the price date in the report. Format (values are an example only): `{"m8g.4xlarge": 0.9275, "m7i.4xlarge": 1.0416}`.
- Go to `graviton-report`.

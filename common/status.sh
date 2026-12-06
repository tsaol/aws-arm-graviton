#!/bin/bash
# Show progress (or the final summary) of a workload's bench.sh on test boxes via SSM.
# Usage: ID=<workload short name> common/status.sh i-aaa i-bbb ...   (add SUMMARY=1 to print res/summary.json)
set -uo pipefail
REGION=${AWS_REGION:?set AWS_REGION}; : "${ID:?set ID (workload short name)}"
[ $# -gt 0 ] || { echo "usage: ID=<name> status.sh <instance-id> ..." >&2; exit 1; }
CMD="tail -3 /root/$ID/progress.log"; [ -n "${SUMMARY:-}" ] && CMD="cat /root/$ID/res/summary.json"
CID=$(aws ssm send-command --region "$REGION" --instance-ids "$@" --document-name AWS-RunShellScript --timeout-seconds 60 \
  --parameters "commands=[\"$CMD\"]" --query Command.CommandId --output text) || exit 1
for _ in $(seq 1 20); do
  [ "$(aws ssm list-command-invocations --region "$REGION" --command-id "$CID" --query 'length(CommandInvocations[?Status==`InProgress`||Status==`Pending`])' --output text)" = 0 ] && break; sleep 3; done
for i in "$@"; do echo "== $i"; aws ssm get-command-invocation --region "$REGION" --command-id "$CID" --instance-id "$i" --query StandardOutputContent --output text; done

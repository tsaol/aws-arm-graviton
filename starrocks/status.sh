#!/bin/bash
# Show progress (or the final summary) of bench.sh on test boxes via SSM.
# Usage: ./status.sh i-aaa i-bbb ...   (add SUMMARY=1 to print summary.json)
REGION=${AWS_REGION:?set AWS_REGION}
CMD='tail -3 /root/srbench/progress.log'; [ -n "${SUMMARY:-}" ] && CMD='cat /root/srbench/res/summary.json'
CID=$(aws ssm send-command --region $REGION --instance-ids "$@" --document-name AWS-RunShellScript --timeout-seconds 60 \
  --parameters "commands=[\"$CMD\"]" --query Command.CommandId --output text)
for n in $(seq 1 20); do
  [ "$(aws ssm list-command-invocations --region $REGION --command-id $CID --query 'length(CommandInvocations[?Status==`InProgress`||Status==`Pending`])' --output text)" = 0 ] && break; sleep 3; done
for i in "$@"; do echo "== $i"; aws ssm get-command-invocation --region $REGION --command-id $CID --instance-id $i --query StandardOutputContent --output text; done

#!/bin/bash
# Launch one test box that runs a workload's bench.sh from user-data (shared by all workloads).
# Usage: common/launch.sh <workload-dir> <instance-type>
#   Required env: AWS_REGION SUBNET_ID SG_ID PROFILE
#     PROFILE: instance profile with only AmazonSSMManagedInstanceCore (results are read via SSM).
#     SG: no inbound rules (no SSH); outbound open (package install, docker pull, git clone).
#   Set by the workload wrapper (e.g. starrocks/launch.sh):
#     ID         short name: work dir /root/$ID, systemd unit $ID.service, tags Name=$ID-<family>, purpose=$ID-temp
#     FILES      files copied from <workload-dir> into /root/$ID (default: bench.sh); bench.sh must be first
#     BENCH_ENV  env assignments passed to bench.sh, e.g. 'SF=100 ROUNDS=3'
#     VOL_GB / VOL_IOPS / VOL_MBPS   gp3 root volume (default 400 / 6000 / 1000)
#     MAX_HOURS  stop the box this many hours after each boot (default 10; EBS is billed until terminate)
#   Optional: NAME (instance Name tag)
# bench.sh contract: runs as root in /root/$ID, writes res/summary.json when finished, skips finished steps on rerun.
set -euo pipefail
WL=${1:?usage: launch.sh <workload-dir> <instance-type>}; TYPE=${2:?usage: launch.sh <workload-dir> <instance-type>}
REGION=${AWS_REGION:?set AWS_REGION}
: "${SUBNET_ID:?set SUBNET_ID}" "${SG_ID:?set SG_ID}" "${PROFILE:?set PROFILE}" "${ID:?set ID (workload short name)}"
FILES=${FILES:-bench.sh}; BENCH_ENV=${BENCH_ENV:-}
VOL_GB=${VOL_GB:-400}; VOL_IOPS=${VOL_IOPS:-6000}; VOL_MBPS=${VOL_MBPS:-1000}; MAX_HOURS=${MAX_HOURS:-10}
DIR=$(cd "$WL" && pwd)
for f in $FILES; do [ -f "$DIR/$f" ] || { echo "missing $DIR/$f" >&2; exit 1; }
  ! grep -qx FILE_EOF "$DIR/$f" || { echo "$f contains a line FILE_EOF (heredoc delimiter)" >&2; exit 1; }; done
case $BENCH_ENV in *\'*) echo "BENCH_ENV must not contain single quotes" >&2; exit 1;; esac
UD=$(mktemp); trap 'rm -f "$UD"' EXIT
{ echo '#!/bin/bash'; echo "mkdir -p /root/$ID"
  for f in $FILES; do echo "cat > /root/$ID/$f <<'FILE_EOF'"; cat "$DIR/$f"; echo 'FILE_EOF'; done
  # run as a boot-time unit: if the box reboots,
  # bench.sh starts again and skips finished steps; it stops once res/summary.json exists
  echo "cat > /etc/systemd/system/$ID.service <<'UNITEOF'"
  echo '[Unit]'; echo 'After=network-online.target docker.service'; echo 'Wants=network-online.target'
  echo '[Service]'; echo 'Type=simple'
  echo "ExecStartPre=-/sbin/shutdown -h +$((MAX_HOURS * 60))"   # safety net on every boot
  echo "ExecStart=/bin/bash -c 'cd /root/$ID || exit 1; [ -f res/summary.json ] || $BENCH_ENV WORK=/root/$ID bash ${FILES%% *} >> run.out 2>&1'"
  echo '[Install]'; echo 'WantedBy=multi-user.target'; echo 'UNITEOF'
  echo "systemctl daemon-reload; systemctl enable --now $ID.service"
} | gzip -9 > "$UD"   # gzip: EC2 user-data is limited to 16 KB; cloud-init accepts gzip
[ "$(wc -c < "$UD")" -le 16384 ] || { echo "user-data $(wc -c < "$UD") bytes > 16 KB EC2 limit" >&2; exit 1; }
[ -n "${PRINT_USERDATA:-}" ] && { gunzip -c "$UD"; exit 0; }   # debug: show the user-data and stop
case $(aws ec2 describe-instance-types --region "$REGION" --instance-types "$TYPE" --query 'InstanceTypes[0].ProcessorInfo.SupportedArchitectures[0]' --output text) in
  arm64) ARCH=arm64;; *) ARCH=x86_64;;
esac
AMI=$(aws ssm get-parameter --region "$REGION" --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-$ARCH --query Parameter.Value --output text)
if [ -n "${DRY_RUN:-}" ]; then   # --dry-run "fails" with DryRunOperation when the request would succeed
  out=$(aws ec2 run-instances --region "$REGION" --image-id "$AMI" --instance-type "$TYPE" --dry-run \
    --subnet-id "$SUBNET_ID" --security-group-ids "$SG_ID" --iam-instance-profile Name="$PROFILE" --user-data fileb://"$UD" 2>&1 || true)
  case $out in *DryRunOperation*) echo "dry run OK: $TYPE ($ARCH)"; exit 0;; *) echo "$out" >&2; exit 1;; esac
fi
aws ec2 run-instances --region "$REGION" --image-id "$AMI" --instance-type "$TYPE" \
  --subnet-id "$SUBNET_ID" --security-group-ids "$SG_ID" --no-associate-public-ip-address \
  --iam-instance-profile Name="$PROFILE" \
  --block-device-mappings "[{\"DeviceName\":\"/dev/xvda\",\"Ebs\":{\"VolumeSize\":$VOL_GB,\"VolumeType\":\"gp3\",\"Iops\":$VOL_IOPS,\"Throughput\":$VOL_MBPS,\"DeleteOnTermination\":true}}]" \
  --instance-initiated-shutdown-behavior stop --metadata-options HttpTokens=required \
  --user-data fileb://"$UD" \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=${NAME:-$ID-${TYPE%%.*}}},{Key=purpose,Value=$ID-temp}]" \
  --query 'Instances[0].[InstanceId,InstanceType]' --output text

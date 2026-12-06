#!/bin/bash
# Launch one test box that runs bench.sh from user-data.
# Usage: SUBNET_ID=subnet-xxx SG_ID=sg-xxx PROFILE=my-ssm-profile ./launch.sh r8g.4xlarge
# PROFILE: instance profile with only AmazonSSMManagedInstanceCore (results are read via SSM).
# SG: no inbound rules needed (no SSH), outbound open (docker pull, git clone).
set -euo pipefail
TYPE=$1; REGION=${AWS_REGION:?set AWS_REGION}
: "${SUBNET_ID:?set SUBNET_ID}" "${SG_ID:?set SG_ID}" "${PROFILE:?set PROFILE}"
SF=${SF:-100}; CONC_LIST=${CONC_LIST:-8 16 32}; DUR=${DUR:-120}; RUNS=${RUNS:-5}; ROUNDS=${ROUNDS:-3}; TAG=${TAG:-4.1.8}
case $(aws ec2 describe-instance-types --region $REGION --instance-types $TYPE --query 'InstanceTypes[0].ProcessorInfo.SupportedArchitectures[0]' --output text) in
  arm64) AMI=$(aws ssm get-parameter --region $REGION --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 --query Parameter.Value --output text);;
  *)     AMI=$(aws ssm get-parameter --region $REGION --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 --query Parameter.Value --output text);;
esac
DIR=$(cd "$(dirname "$0")" && pwd); UD=$(mktemp)
for f in bench.sh summary.py; do [ -f "$DIR/$f" ] || { echo "missing $DIR/$f" >&2; exit 1; }; done
{ echo '#!/bin/bash'; echo 'mkdir -p /root/srbench'
  echo "cat > /root/srbench/bench.sh <<'BENCHEOF'"; cat "$DIR/bench.sh"; echo 'BENCHEOF'
  echo "cat > /root/srbench/summary.py <<'SUMEOF'"; cat "$DIR/summary.py"; echo 'SUMEOF'
  # run as a boot-time unit: if the box reboots,
  # bench.sh starts again and skips finished steps (datagen); it stops once summary.json exists
  echo "cat > /etc/systemd/system/srbench.service <<'UNITEOF'"
  echo '[Unit]'; echo 'After=network-online.target docker.service'; echo 'Wants=network-online.target'
  echo '[Service]'; echo 'Type=simple'
  echo 'ExecStartPre=-/sbin/shutdown -h +600'   # safety net on every boot: stop after 10h (EBS still billed until terminate)
  echo "ExecStart=/bin/bash -c 'cd /root/srbench || exit 1; [ -f res/summary.json ] || SF=$SF CHUNKS=16 CONC_LIST=\"$CONC_LIST\" DUR=$DUR RUNS=$RUNS ROUNDS=$ROUNDS TAG=$TAG WORK=/root/srbench bash bench.sh >> run.out 2>&1'"
  echo '[Install]'; echo 'WantedBy=multi-user.target'; echo 'UNITEOF'
  echo 'systemctl daemon-reload; systemctl enable --now srbench.service'
} | gzip -9 > $UD   # gzip: EC2 user-data is limited to 16 KB; cloud-init accepts gzip
[ $(wc -c < $UD) -le 16384 ] || { echo "user-data $(wc -c < $UD) bytes > 16 KB EC2 limit" >&2; rm -f $UD; exit 1; }
aws ec2 run-instances --region $REGION --image-id $AMI --instance-type $TYPE \
  --subnet-id $SUBNET_ID --security-group-ids $SG_ID --no-associate-public-ip-address \
  --iam-instance-profile Name=$PROFILE \
  --block-device-mappings '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":400,"VolumeType":"gp3","Iops":6000,"Throughput":1000,"DeleteOnTermination":true}}]' \
  --instance-initiated-shutdown-behavior stop --metadata-options HttpTokens=required \
  --user-data fileb://$UD \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=${NAME:-srbench-${TYPE%%.*}}},{Key=purpose,Value=srbench-temp}]" \
  --query 'Instances[0].[InstanceId,InstanceType,Placement.AvailabilityZone]' --output text
rm -f $UD

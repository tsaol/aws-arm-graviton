# Rules for Graviton tests and reports

- **Same conditions**: in each comparison, give every instance type the same vCPU count, EBS volume type and size, OS version, software version and settings. Do not tune for one architecture. Use official multi-arch images or packages.
- **vCPU is not the same as a core**: Graviton has 1 physical core per vCPU. Intel and AMD x86 types with SMT have 2 vCPUs per core. Show both numbers.
- **Repeat**: use at least 3 instances per type and 3 rounds per instance. Use the instance as the sample unit: the mean of its rounds is one value. Report the mean ± 95% CI (t distribution), and a bootstrap 95% CI for each ratio. If a ratio's CI contains 1.00, report "no significant difference".
- **Check results**: compare a checksum of every query result across all instances. If results differ, find out why before you publish any speed numbers.
- **Cost**: base conclusions on cost per query (hourly price ÷ queries per hour), not only on latency. Use the Linux On-Demand price for the Region of the test. State the price date and link to https://aws.amazon.com/ec2/pricing/on-demand/.
- **Security**: put test instances in a private subnet. Use a security group with no inbound rules. Do not use SSH; connect only through AWS Systems Manager (SSM). Use an instance profile whose role has only the AmazonSSMManagedInstanceCore policy. Terminate every instance as soon as its result is saved.
- **Publishing**: reports and repositories contain scripts, raw results, statistics and figures. They never contain account IDs, VPC / subnet / security group / instance IDs, IP addresses, customer names, or internal incidents of the test itself (capacity errors, reboots of test instances).
- **Ask first**: launching instances, raising quotas and making anything public need the user's explicit OK.

# aws-arm-graviton

AWS Graviton（Arm）资料集合：包括 Graviton 的背景介绍、选型建议，以及各类工作负载在 Graviton 上的实测。每个目录是一个独立的主题，实测目录附带可复现的脚本、原始数据和报告。内容会持续增加。

## 结论速览

| 工作负载 | 对比 | 成本 | 速度 | 详情 |
| --- | --- | --- | --- | --- |
| StarRocks（OLAP） | r8g 对 r7i | −40% | 单查询 1.52× | [报告](starrocks/REPORT.md) |
| StarRocks（OLAP） | r8g 对 r8i（最新一代 Intel） | −33% | 单查询 1.22× | [报告](starrocks/REPORT.md) |
| StarRocks（OLAP） | m9g 对 m8g（Graviton5 对 Graviton4） | −15% | 单查询 1.33× | [报告](starrocks/REPORT.md) |
| ClickHouse（OLAP） | r8g 对 r7i（4xlarge / 8xlarge） | −46% / −47% | 单查询 1.56× | [报告](clickhouse/REPORT.md) |
| ClickHouse（OLAP） | m8g 对 m8i（4xlarge / 8xlarge） | −40% / −46% | 单查询 1.35× / 1.41× | [报告](clickhouse/REPORT.md) |
| PySpark（数据处理） | m8g 对 m7i（2xlarge，单台） | −21% | 合计 1.13× | [指南](pyspark/README.md) |
| PySpark（数据处理） | m8g 对 m8i（2xlarge，单台） | −11% | 合计 0.95×（Graviton 稍慢，单价低） | [指南](pyspark/README.md) |

- StarRocks、ClickHouse：每种机型 3 台、每台 3 轮（StarRocks 为 16 vCPU 机型，ClickHouse 为 16 和 32 vCPU 机型），成本为每查询成本，置信区间和测试条件见各报告。
- PySpark：每种机型 1 台、3 轮，8 vCPU 单机模式，成本和速度按 5 个计算任务的合计耗时计算；不同任务差异较大（逐行 Python UDF 上 Graviton 优势最大），详见指南 6.3 节。
- 成本为按需价格下的变化，负值表示 Graviton 更便宜；速度 > 1 表示 Graviton 更快。

## 指南

| 目录 | 内容 |
| --- | --- |
| [graviton/](graviton/) | Graviton 是什么、实例命名规则、Graviton1→5 的代际差异、各代实例家族、选型建议 |
| [graviton/os-support.md](graviton/os-support.md) | 各 Linux 发行版在 Graviton 上的支持情况、内存页大小、维护期限，以及从 CentOS 7 迁移的选择 |

## 工作负载实测

| 目录 | 工作负载 | 内容 | 状态 |
| --- | --- | --- | --- |
| [starrocks/](starrocks/) | OLAP 数据库 | StarRocks 4.1 SSB SF100：7 种 4xlarge 机型（Graviton5、Graviton4、Intel 7i/8i）× 3 台 × 3 轮；[常见问题](starrocks/FAQ.md)（操作系统、AVX2、多节点、混部等） | 完成（2026-12-05） |
| [clickhouse/](clickhouse/) | OLAP 数据库 | ClickHouse 26.8 ClickBench：14 种机型（r/m 系列 × 4xlarge、8xlarge）× 3 台 × 3 轮 | 完成（2026-12-06） |
| [pyspark/](pyspark/) | 数据处理 | PySpark 任务迁移指南：依赖盘点工具（check_deps.py、Porting Advisor 对比）、常见问题，以及 11 个测试任务在 arm64 和 x86_64 上的结果核对 | 完成（2026-12-09）：兼容性测试，以及 3 种 2xlarge 机型的单机耗时和成本对比 |

## 方法和工具

- [docs/methodology.md](docs/methodology.md)：所有实测共同遵循的方法，包括对比对象、配置、流程、结果核对、统计、成本、安全和发布内容。
- [docs/new-workload.md](docs/new-workload.md)：新增工作负载时的目录结构、`bench.sh` 约定、报告结构和发布前检查清单。
- [kiro-power/](kiro-power/graviton-workload-migration/)：Kiro Power，借助 Arm MCP Server 和本仓库的脚本，把“检查 arm64 兼容性 → 对比测试 → 输出报告”三步交给 AI 助手执行。
- [common/](common/)：通用脚本。`launch.sh` 在私有子网中启动一台测试机，并通过 user-data 自动执行测试；`status.sh` 通过 SSM 查看进度和结果；`fleet.py` 执行整批测试，测试完成后取回结果并终止实例。
- [tools/check.sh](tools/check.sh)：仓库自检，包括环境标识扫描、脚本语法、本地链接，以及从原始数据重新计算统计结果。每次提交前运行，GitHub Actions 也会运行。

## 目录结构

```text
aws-arm-graviton/
├── graviton/          # 指南：Graviton 说明、操作系统支持（os-support.md）
├── starrocks/         # 实测：脚本、报告、常见问题（FAQ.md）、results/<日期>/
├── clickhouse/        # 实测：脚本、报告、results/<日期>/
├── pyspark/           # 迁移指南：依赖盘点工具、测试任务、results/<日期>/
├── common/            # 各实测共用的 launch.sh、status.sh、fleet.py
├── kiro-power/        # Kiro Power：graviton-workload-migration
├── docs/              # 实测方法、新增工作负载的说明
└── tools/check.sh     # 仓库自检
```

## 许可证

本仓库采用 [Apache License 2.0](LICENSE)。

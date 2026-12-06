# aws-arm-graviton

AWS Graviton（Arm）资料集合：包括 Graviton 的背景介绍、选型建议，以及各类工作负载在 Graviton 上的实测。每个目录是一个独立的主题，实测目录附带可复现的脚本、原始数据和报告。内容会持续增加。

## 指南

| 目录 | 内容 |
| --- | --- |
| [graviton/](graviton/) | Graviton 是什么、实例命名规则、Graviton1→5 的代际差异、各代实例家族、选型建议 |

## 工作负载实测

| 目录 | 工作负载 | 内容 | 状态 |
| --- | --- | --- | --- |
| [starrocks/](starrocks/) | OLAP 数据库 | StarRocks 4.1 SSB SF100：7 种 4xlarge 机型（Graviton5、Graviton4、Intel 7i/8i）× 3 台 × 3 轮。[正式报告](starrocks/REPORT.md)：r8g 对 r7i 每查询成本 −40% | 完成（2026-12-05） |
| clickhouse/ | OLAP 数据库 | ClickHouse 在 Graviton 与 x86 上的对比测试 | 计划中 |

## 实测的共同原则

- 所有机型放在同一个子网，用同样的 vCPU、内存和 EBS 配置。
- 使用同一个软件版本和官方的多架构镜像，不做针对某个架构的调优。
- 除了看速度，还要核对结果：Arm 和 x86 的查询结果用 md5 比对。
- 按“每查询成本”下结论，不只看延迟。价格用按需价，并写明取价日期。
- 测试机放在私有子网，没有入站规则，只用 SSM 访问，不开 22 端口。测完就终止。

## 许可证

本仓库采用 [Apache License 2.0](LICENSE)。

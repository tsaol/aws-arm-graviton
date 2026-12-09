# StarRocks 迁移到 Graviton：常见问题

本文回答评估 StarRocks 迁移到 AWS Graviton 时的常见问题。测试数据见 [REPORT.md](REPORT.md)，操作系统的通用说明见 [../graviton/os-support.md](../graviton/os-support.md)。

## 1. 操作系统

### 1.1 CentOS 7 能不能在 Graviton 上运行 StarRocks？

不能。AWS 官方说明 CentOS 7 只支持第一代 A1 实例，不支持 Graviton2 及以后的实例（包括 r8g、m8g 使用的 Graviton4 和 m9g 使用的 Graviton5）。CentOS 7 也已于 2024-06-30 结束维护，不再有安全更新。

即使继续使用 x86，StarRocks 4.2 起也无法在 CentOS 7 上运行：StarRocks 官方文档说明，4.2 起的二进制包要求 glibc 2.34 及以上，EL7、EL8 系统都不满足（[部署前提](https://docs.starrocks.io/docs/deployment/preparation/deployment_prerequisites/)）。因此升级操作系统是两条路线都要做的工作，可以与迁移到 Graviton 一并规划。

### 1.2 Rocky Linux 9 能不能运行？

可以。AWS 官方支持表中，Rocky Linux 8.4 及以后的版本都支持 Graviton（其中 8.x 在 arm64 上使用 64KB 内存页，见 1.3 节）；Rocky 官方也在 AWS 上发布了 arm64 的 Rocky 9 AMI。Rocky 9 的 glibc 是 2.34，满足 StarRocks 4.2 起的要求。

2026-12-09 在一台 Graviton5 实例上用 Rocky Linux 9.9 容器（arm64，4KB 内存页，glibc 2.34）实测了两个版本的官方二进制包，FE 与 BE 部署在同一个容器中，建表、写入 100 万行并查询：

| 二进制包 | 版本 | 结果 |
| --- | --- | --- |
| `StarRocks-4.1.8-centos-arm64.tar.gz` | 4.1.8-b16342f | FE、BE 正常启动，写入和查询结果正确 |
| `StarRocks-4.2.0-rocky-arm64.tar.gz` | 4.2.0-b7e1090 | FE、BE 正常启动，写入和查询结果正确 |

- Java 使用 Rocky 9 软件源中的 OpenJDK 17。StarRocks 4.2.0 启动时提示将不再支持 JDK 17，建议使用 JDK 21 或更高版本。
- 需要安装 `which` 等基础命令，FE 的启动脚本会用到它；还需要设置 `JAVA_HOME`，否则 BE 中依赖 JNI 的功能不可用。
- 这次测试的是 Rocky 9 的用户态环境（系统库和软件包），内核用的是宿主机的 Amazon Linux 2023 内核，两者的内存页都是 4KB。生产部署前，建议在 Rocky 9 的 arm64 AMI 上再做一次完整验证。

### 1.3 推荐用哪个操作系统？

新部署建议用 Rocky Linux 9、AlmaLinux 9、RHEL 9、Amazon Linux 2023 或 Ubuntu 22.04 / 24.04。原来使用 CentOS 7 的，迁移到 Rocky Linux 9 或 AlmaLinux 9 改动最小。

不建议在 Graviton 上使用 RHEL / Rocky / AlmaLinux 8：这些系统在 arm64 上使用 64KB 内存页，与 x86_64 的 4KB 不同，部分按 4KB 页编译的软件会无法启动。本仓库没有在 64KB 页的系统上测试 StarRocks。

### 1.4 StarRocks 提供哪些 arm64 安装方式？

2026-12-09 核实：

| 版本 | arm64 二进制包 | 官方 Docker 镜像（arm64） |
| --- | --- | --- |
| 4.1.8 | `StarRocks-4.1.8-centos-arm64.tar.gz`、`StarRocks-4.1.8-ubuntu-arm64.tar.gz` | `starrocks/allin1-ubuntu`、`fe-ubuntu`、`be-ubuntu`、`cn-ubuntu` 均同时提供 amd64 和 arm64 |
| 4.2.0 | `StarRocks-4.2.0-rocky-arm64.tar.gz`、`StarRocks-4.2.0-ubuntu-arm64.tar.gz` | `fe-ubuntu`、`be-ubuntu` 均同时提供 amd64 和 arm64 |

二进制包从 `https://releases.starrocks.io/starrocks/` 下载。本仓库的性能测试使用的是官方 Docker 镜像 `starrocks/allin1-ubuntu:4.1.8`。

## 2. CPU 和指令集

### 2.1 StarRocks 官方文档建议生产环境用 x86，为什么还要迁移到 Graviton？

StarRocks 部署文档写道，StarRocks 依赖 AVX2 指令集发挥向量化能力，因此“强烈建议”生产环境使用 x86 CPU。这条建议的用意是提醒用户确认 x86 机器支持 AVX2。StarRocks 同时发布 arm64 的二进制包和 Docker 镜像。

本仓库的实测结果（[REPORT.md](REPORT.md)）：在 SSB SF100 上，r8g（Graviton4）的单查询速度比 r7i 快 52%、每查询成本低 40%；21 台机器的查询结果 md5 完全一致。测试脚本和原始数据均已公开，可以在自己的账号中复现。

### 2.2 同样是 16 vCPU，为什么 Graviton 更快？

Graviton 的 16 个 vCPU 是 16 个物理核；同规格的 Intel 实例是 8 个物理核，开启超线程后为 16 个线程。OLAP 的扫描和聚合会充分占用每个核的执行单元和缓存，超线程带来的提升有限，所以 Graviton 的实际算力更强。详见 [../graviton/](../graviton/) 第 2 节。

## 3. 测试结论的适用范围

### 3.1 我们是多节点集群（或存算分离），结论还成立吗？

本仓库只测了单节点、存算一体的部署，没有覆盖节点之间的数据交换（shuffle）、网络开销和存算分离（shared-data）模式。单节点结果可以作为方向判断，多节点和存算分离场景建议用自己的数据和查询做一次小规模验证。

### 3.2 我们有 Savings Plans 或企业折扣，成本结论还准吗？

报告使用按需价格。不同机型的折扣比例可能不同，需要用实际价格重算。报告提供了每种机型的吞吐（QPS）和每查询耗时，代入自己的价格即可得到每查询成本。性能差异（例如单查询速度提高约 50%）与价格无关。

### 3.3 导入、高并发点查、物化视图刷新的表现如何？

- 导入：r8g 与 r8i 接近，比 r7i 稍快（见 REPORT.md 6.4 节）。
- 高并发点查、物化视图刷新、数据湖外表查询：本仓库没有测试。

## 4. 迁移方式

### 4.1 能不能逐台替换，让集群里的 x86 和 arm64 节点混用？

不建议在同一个集群中长期混用两种架构的 BE 节点。查询会受最慢节点的制约，问题排查也更复杂。建议按集群或按节点组整体切换，先从非核心集群开始。

### 4.2 我们有 Java UDF、自研插件和监控代理，arm64 上能用吗？

- Java UDF 一般无需修改。带本地库（`.so`）的 jar 需要确认有 arm64 版本。
- 自研插件、监控代理和运维脚本中的二进制程序需要 arm64 版本。
- 可以用本仓库的 [check_deps.py](../pyspark/check_deps.py) 扫描 jar 和目录中的本地库，用 [Kiro Power](../kiro-power/graviton-workload-migration/) 中的 Arm MCP Server 检查容器镜像。

### 4.3 上线前还要注意什么？

- 确认目标机型在所用区域和可用区有足够容量。大集群可以用按需容量预留（ODCR）锁定容量，或者准备几个可互相替换的机型。
- 热数据应能放进内存。数据量较大时优先选 r 系列（内存优化型），见 REPORT.md 6.5 节。

### 4.4 测试结果是否可信？

测试脚本、原始数据和统计方法全部公开：每种机型 3 台、每台 3 轮，给出 95% 置信区间，所有机器的查询结果 md5 一致。可以按 [REPORT.md](REPORT.md) 第 9 节在自己的账号中复现，按需费用约 $18。

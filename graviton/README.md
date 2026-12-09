# Graviton 说明：是什么、实例家族、代际差异

> 操作系统的支持情况见 [os-support.md](os-support.md)。

这篇是给做迁移评估的人看的背景说明。实测结果在 [../starrocks/](../starrocks/)。

- 文中的 AWS 数字都来自官方页面或 EC2 API（`describe-instance-types`），出处见文末「参考资料」。
- 「AWS 称…」表示这是 AWS 官方宣称的数字，不是我们测出来的。
- 查不到官方数字的地方标注「未查到官方数字」，不做推测。
- 资料核对日期：2026-12-05（UTC+8）。

## 1. Graviton 是什么

- **Graviton** 是 AWS 自己设计的服务器 CPU，用 64 位 Arm 指令集。从第二代起用的是 Arm 的 **Neoverse** 核心（Neoverse 是 Arm 给服务器用的 CPU 核心设计）。
- 所有 Graviton 实例都跑在 **Nitro** 上。Nitro 是 AWS 的一套专用硬件加一个轻量级虚拟化层，把网络、存储、虚拟化等工作从主 CPU 上卸载下来，因此虚拟化开销很小。
- 第一代在 2018 年随 A1 实例发布，到现在已经是第五代（Graviton5）。

**为什么要迁**（以下都是 AWS 的说法）：

- 价格：AWS 称 Graviton 实例比同类 x86 实例便宜最多 20%。
- 能耗：AWS 称同样性能下最多少用 60% 的电。
- 软件：主流 Linux 发行版、容器、Java/Python/Go 等都支持 arm64。解释型语言通常无需修改代码；C/C++ 扩展需重新编译；使用 x86 专用指令（如手写 SIMD）的代码需修改。

## 2. EC2 实例命名规则

以 `r8gd.4xlarge` 为例：

| 位置 | 例子 | 含义 |
| --- | --- | --- |
| 系列（第 1 位） | `r` | 实例用途。r = 内存优化 |
| 代（第 2 位） | `8` | 第几代。数字越大越新 |
| 选项（第 3 位起） | `g` `d` | g = Graviton 处理器；d = 带本地 NVMe 盘（instance store） |
| 规格（点号后） | `4xlarge` | 大小。4xlarge = 16 vCPU |

**常见系列**：

- `m` 通用（1 vCPU : 4 GiB）
- `c` 计算优化（1 vCPU : 2 GiB）
- `r` 内存优化（1 vCPU : 8 GiB）
- `x` 内存密集（Graviton 上是 1 vCPU : 16 GiB）
- `t` 突发性能（平时低负载，用积分换短时高性能）
- `i` / `im` / `is` 存储优化（大容量本地 NVMe）
- `g` 图形 GPU（G5g）
- `hpc` 高性能计算

**常见选项字母**：

- `g` Graviton；`i` Intel。所以 `m7g` / `m7i` 是同一代通用型实例的两种 CPU 版本。
- `d` 带本地 NVMe 盘。盘上的数据在实例停止后会丢失，适合存放缓存和临时文件。
- `n` 网络和 EBS 带宽更高。
- `b` 块存储（EBS）性能更高。
- `e` 存储优化类里表示盘更大（如 `i8ge`），内存优化类里表示内存更多。
- `z` 高主频（如预览中的 `x9gdz`）。

**规格大小**：`medium`=1，`large`=2，`xlarge`=4，`2xlarge`=8，`4xlarge`=16，`8xlarge`=32 … `48xlarge`=192 vCPU。`metal` 是裸金属，不经过虚拟化层。

### vCPU 不等于 vCPU：同样 16 vCPU，物理核数可能差一倍

- **Graviton 没有超线程**（SMT，一个物理核同时跑两个线程）。1 vCPU = 1 个物理核。
- **Intel 实例**默认开超线程，1 vCPU = 半个物理核（一个超线程）。

EC2 `describe-instance-types` 查到的 4xlarge：

| 实例 | vCPU | 物理核 | 每核线程 | 持续主频（GHz） |
| --- | --- | --- | --- | --- |
| m9g.4xlarge（Graviton5） | 16 | 16 | 1 | 3.3 |
| m8g / r8g.4xlarge（Graviton4） | 16 | 16 | 1 | 2.8 |
| m7i / r7i.4xlarge（Intel） | 16 | 8 | 2 | 3.2 |

所以「同 vCPU 对比」实际上是以 16 个 Graviton 核与 8 个 Intel 核（16 线程）相比。比较 vCPU 单价时要先认清这一点。这也是 CPU 满负载时 Graviton 性能通常更稳定的原因：不会有两个线程争抢同一个核的执行单元和 L1/L2 缓存。

## 3. 代际对比：Graviton1 → 5

| 项目 | Graviton1 | Graviton2 | Graviton3 / 3E | Graviton4 | Graviton5 |
| --- | --- | --- | --- | --- | --- |
| 发布 | 2018-11（A1） | 2019-12 | 2021-11（3E：2022-11） | 2023-11 预览 | 2025 re:Invent 预览，2026 GA |
| 核心 | Arm 64 位（未查到官方核心型号） | Neoverse N1 | Neoverse V1 | Neoverse V2 | Neoverse V3 |
| 指令集版本 | 未查到 | Armv8.2-a | Armv8.4-a | Armv9.0-a | Armv9.2-a |
| 主频 | 未查到 | 2.5 GHz | 2.6 GHz | 2.8 GHz（48xlarge 为 2.7） | 3.3 GHz |
| 每芯片核数 | 最大实例 16 vCPU | 64 | 64 | 96（48xlarge 是双路共 192） | 192 |
| L2（每核） | 未查到 | 1 MB | 1 MB | 2 MB | 2 MB |
| 共享末级缓存 | 未查到 | 32 MB | 32 MB | 36 MB | ≤16xlarge：每 NUMA 48 MB；24/48xlarge：每 NUMA 96 MB |
| 内存 | 未查到 | 8 通道 DDR4 | 8 通道 DDR5 | 12 通道 DDR5-5600（48xlarge 为 24 通道） | 12 通道 DDR5-8800 |
| SIMD（向量） | 未查到 | 2 × 128 位 NEON | 4 × 128 位 NEON / 2 × 256 位 SVE | 4 × 128 位 NEON/SVE（新增 SVE2） | 4 × 128 位 NEON/SVE |
| NUMA 节点 | 1 | 1 | 1 | 1（48xlarge 为 2） | 1（16xlarge 和 48xlarge 为 2） |
| 最大规格（通用型） | a1.4xlarge / metal：16 vCPU | m6g.16xlarge：64 vCPU | m7g.16xlarge：64 vCPU | m8g.48xlarge：192 vCPU | m9g.48xlarge：192 vCPU |
| 通用型最大网络 / EBS | 10 / 3.5 Gbps | 25 / 19 Gbps | 30 / 20 Gbps | 50 / 40 Gbps | 100 / 72 Gbps |
| 网络优化型最大网络 | — | c6gn：100 Gbps | c7gn：200 Gbps | c8gn / m8gn：600 Gbps | 未查到（n 型号尚未发布） |

**几个名词**：

- **NEON**：Arm 的 128 位定宽向量指令，类似 x86 的 SSE。
- **SVE / SVE2**：Arm 的可变长度向量指令。同一份代码不用改就能跑在不同向量宽度的芯片上。Graviton3 的 SVE 是 256 位；Graviton4、5 是 128 位，但每核有 4 条向量通路。AWS 的编译建议对 Graviton3/4/5 都用 `-mcpu=neoverse-512tvb`。
- **NUMA**：内存分成几块，每块离一部分核更近。跨块访问更慢。一个实例只有 1 个 NUMA 节点时不用考虑这个问题。
- **双路（dual-socket）**：一台机器两颗 CPU。Graviton4 的 `*.48xlarge`（如 r8g.48xlarge）用了两颗芯片。AWS 的 Neptune 文档说 r8g.large 到 r8g.24xlarge 都在一颗芯片上，48xlarge 跨两颗。因此从 24xlarge 扩到 48xlarge，性能不一定线性增长。

**在一台 m9g.2xlarge（Graviton5）上用 `lscpu` 看到的**：1 线程/核，L1d 64 KB/核，L2 2 MB/核，L3 48 MB，1 个 NUMA 节点。CPU 标志里有 `sve sve2 svebf16 sveaes i8mm bf16`，和上表一致。

**AWS 称的各代提升（均与上一代相比）**：

- Graviton2 对 A1：AWS 称性能最多 7 倍，浮点性能 2 倍，内存访问最多快 5 倍；比第 5 代 x86 实例（M5/C5/R5）性价比最多高 40%。
- Graviton3 对 Graviton2：AWS 称计算性能最多高 25%，浮点和加密最多 2 倍，机器学习最多 3 倍（支持 bfloat16）；DDR5 内存带宽比 DDR4 高 50%。
- Graviton3E 对 Graviton3：AWS 称向量指令性能最多高 35%（用于 Hpc7g、C7gn）。
- Graviton4 对 Graviton3：AWS 称整体性能最多高 30%，数据库最多快 40%，Web 应用 30%，大型 Java 应用 45%；最大实例的 vCPU 和内存最多是上一代的 3 倍。
- Graviton5 对 Graviton4：AWS 称计算性能最多高 25%，数据库最多快 30%，Web 应用和机器学习推理最多快 35%；L3 缓存 5 倍，核间延迟最多低 33%；最大规格的网络和 EBS 带宽最多 2 倍。

## 4. 每一代有哪些实例家族

| 代 | 家族 | 用途 |
| --- | --- | --- |
| Graviton1 | a1 | 通用，首款 Arm 实例，已是上一代实例 |
| Graviton2 | m6g / m6gd | 通用 |
| | c6g / c6gd / c6gn | 计算优化；c6gn 网络增强 |
| | r6g / r6gd | 内存优化 |
| | t4g | 突发性能（t4g.small 有免费试用，到 2026-12-31） |
| | x2gd | 内存密集（1:16） |
| | i4g / im4gn / is4gen | 存储优化（本地 NVMe） |
| | g5g | 带 NVIDIA GPU 的图形实例 |
| Graviton3 | m7g / m7gd，c7g / c7gd，r7g / r7gd | 通用 / 计算 / 内存 |
| Graviton3E | c7gn | 网络增强，最高 200 Gbps |
| | hpc7g | 高性能计算，200 Gbps EFA |
| Graviton4 | m8g / m8gd，c8g / c8gd，r8g / r8gd | 通用 / 计算 / 内存，最大到 48xlarge |
| | m8gn / c8gn / r8gn | 网络增强，最高 600 Gbps |
| | m8gb / c8gb / r8gb | EBS 增强（m8gb 最高 300 Gbps EBS） |
| | x8g | 内存密集，最大 3 TiB |
| | i8g / i8ge | 存储优化；i8ge 盘更大（最大 120 TB） |
| Graviton5 | m9g / m9gd | 通用，2026 年 GA |
| | c9g / c9gd | 计算优化，2026-06-30 GA |
| | r9g / r9gd | 内存优化，已 GA |
| | t9g | 突发性能，2026-11 GA，只有 nano 到 medium 四个规格 |
| | x9gdz | 高主频版 Graviton5，1:16，最大 96 vCPU，2026-12-01 预览 |
| | x9g / x9gd / i9g / i9ge | EC2 API 里已能查到；未查到发布公告 |

注：家族列表来自 aws-graviton-getting-started 的处理器表、各实例页面和 What's New，再用 `describe-instance-types` 核对过。

## 5. Graviton5 新在哪里

- **核心**：Neoverse V3，Armv9.2-a，3.3 GHz（Graviton4 是 2.8 GHz）。
- **单芯片 192 核**：Graviton4 要两颗芯片才到 192 vCPU，Graviton5 一颗就够。但 getting-started 指南写明 16xlarge 和 48xlarge 有 2 个 NUMA 节点。
- **内存**：DDR5-8800（Graviton4 是 DDR5-5600）。AWS 称这是云上最快的内存，也是 AWS 首款支持 PCIe Gen6 的 CPU。
- **缓存**：AWS 称 L3 是上一代的 5 倍。
- **I/O**：m9g.48xlarge 网络 100 Gbps、EBS 72 Gbps（m8g.48xlarge 是 50 / 40）。小规格也有提升，比如 4xlarge 网络从「最高 15」变成「最高 17」Gbps，EBS 从「最高 10」变成「最高 12」Gbps。支持 IBC（Instance Bandwidth Configuration），可以在网络和 EBS 之间调整最多 25% 的带宽。
- **安全**：第六代 Nitro，新增 Nitro Isolation Engine，用形式化验证（用数学方法证明程序行为）来保证实例之间相互隔离。

## 6. 怎么选：对 OLAP（StarRocks）意味着什么

- **BE 用内存优化型**。StarRocks 的 BE（计算和存储节点）对内存需求大：hash join、聚合、page cache 都在内存里。r 系列（1:8）是默认选择；数据量小或需要控制成本时，可以对比测试 m 系列（1:4）。FE 是元数据节点，m 系列就够了。
- **要本地缓存就选 `d` 型号**。存算分离或者用数据湖时，本地 NVMe 适合做 data cache 和 spill（内存不够时落盘）。本地盘上的数据在实例停止后即丢失，只能存放可重建的数据。
- **避开最大的双路 / 多 NUMA 规格**。r8g.48xlarge 跨两颗芯片，m9g 的 16xlarge 和 48xlarge 有 2 个 NUMA 节点。不做 NUMA 绑定时，跨节点访问内存会降低扫描和 join 的性能。一般用 24xlarge 以下的单 NUMA 规格，通过增加 BE 节点横向扩展。
- **先确认容量**。上生产前先试开所需机型，大集群可以用 ODCR（按需容量预留）锁定容量。
- **多准备几个可替换的机型**。比如 r8g / r7g / r8gd 同时写进 Auto Scaling 或 Spot Fleet 的候选列表，在容量不足或 Spot 中断时都能更灵活地切换。注意同一个集群里的 BE 最好用同一代，否则查询性能会受最慢节点的制约。
- **用每查询成本下结论**：同 vCPU 下 Graviton 是 16 个物理核对 Intel 的 8 个核（见第 2 节），再乘上每小时单价，评估单次查询的成本。

## 7. 测试机型的按需价格（4xlarge）

Linux，按需，USD/小时。2026-12-05 取自 AWS 公开价格数据。按需价格各地不同：请主要看机型之间的比值，再用自己使用地点的价格重算。

| 实例 | 处理器 | vCPU | 内存（GiB） | USD/小时 | 对比 |
| --- | --- | --- | --- | --- | --- |
| r8g.4xlarge | Graviton4 | 16 | 128 | 1.13696 | 比 r7i 便宜约 11% |
| r7i.4xlarge | Intel | 16 | 128 | 1.2768 | — |
| m8g.4xlarge | Graviton4 | 16 | 64 | 0.92752 | 比 m7i 便宜约 11% |
| m7i.4xlarge | Intel | 16 | 64 | 1.0416 | — |
| m9g.4xlarge | Graviton5 | 16 | 64 | 1.01104 | 比 m8g 贵约 9%，比 m7i 便宜约 3% |
| c9g.4xlarge | Graviton5 | 16 | 32 | 0.87248 | 内存只有一半，不宜与上述机型直接比较 |

价格会变，正式评估前以 [EC2 按需价格页](https://aws.amazon.com/ec2/pricing/on-demand/) 为准。

## 8. 参考资料

AWS 官方页面：

- AWS Graviton 总览：<https://aws.amazon.com/ec2/graviton/>
- EC2 实例命名规则：<https://docs.aws.amazon.com/ec2/latest/instancetypes/instance-type-names.html>
- EC2 上一代实例规格（A1 核数）：<https://docs.aws.amazon.com/ec2/latest/instancetypes/pg.html>
- M8g 实例页（DDR5-5600、M8gn/M8gb）：<https://aws.amazon.com/ec2/instance-types/m8g/>
- M9g 实例页：<https://aws.amazon.com/ec2/instance-types/m9g/>
- C7g 实例页（Graviton3 / 3E 提升）：<https://aws.amazon.com/ec2/instance-types/c7g/>
- News Blog：Graviton2 预告：<https://aws.amazon.com/blogs/aws/coming-soon-graviton2-powered-general-purpose-compute-optimized-memory-optimized-ec2-instances/>
- News Blog：C7g / Graviton3 预览：<https://aws.amazon.com/blogs/aws/join-the-preview-amazon-ec2-c7g-instances-powered-by-new-aws-graviton3-processors/>
- News Blog：R8g / Graviton4 预览（含各代历史）：<https://aws.amazon.com/blogs/aws/join-the-preview-for-new-memory-optimized-aws-graviton4-powered-amazon-ec2-instances-r8g/>
- News Blog：R8g GA：<https://aws.amazon.com/blogs/aws/aws-graviton4-based-amazon-ec2-r8g-instances-best-price-performance-in-amazon-ec2/>
- News Blog：M9g / M9gd GA：<https://aws.amazon.com/blogs/aws/now-available-amazon-ec2-m9g-and-m9gd-instances-powered-by-new-aws-graviton5-processors/>
- News Blog：R9g / R9gd GA：<https://aws.amazon.com/blogs/aws/amazon-ec2-r9g-and-r9gd-instances-powered-by-aws-graviton5-processors-are-now-generally-available/>
- What's New：C9g / C9gd GA：<https://aws.amazon.com/about-aws/whats-new/2026/06/ec2-c9g-c9gd-instances-graviton5-processors-available/>
- What's New：T9g GA：<https://aws.amazon.com/about-aws/whats-new/2026/11/ec2-t9g-instances-ga/>
- What's New：X9gdz 预览：<https://aws.amazon.com/about-aws/whats-new/2026/12/high-frequency-graviton5-ec2-x9gdz/>
- Neptune 选型文档（r8g 双路说明）：<https://docs.aws.amazon.com/neptune/latest/userguide/instance-types.html>
- 白皮书：Graviton 无 SMT、每 vCPU 是物理核：<https://docs.aws.amazon.com/whitepapers/latest/financial-services-grid-computing/graviton-instances.html>
- AWS Graviton Getting Started（处理器对比表）：<https://github.com/aws/aws-graviton-getting-started>

自己查的：

- `aws ec2 describe-instance-types`：vCPU、物理核、每核线程、内存、网络、EBS、主频、各家族最大规格。
- 一台 m9g.2xlarge 上的 `lscpu`：Graviton5 缓存和 CPU 标志。

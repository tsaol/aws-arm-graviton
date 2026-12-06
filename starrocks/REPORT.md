# StarRocks 在 Graviton 上的性能与成本评估

**StarRocks 4.1.8 · SSB SF100 · 7 种 4xlarge 机型 × 3 台 × 3 轮 · 测试日期 2026-12-05**

> 数据表见 [results/2026-12-05/DATA.md](results/2026-12-05/DATA.md)，原始数据是同一目录下 21 个 JSON 文件，统计结果在 `stats.json`。本文所有数字都可以用 [report.py](report.py) 从原始数据重新算出来。

## 1. 摘要

我们用 7 种 16 vCPU 机型跑 StarRocks 单机 SSB SF100 基准测试，其中 3 种是 Graviton，4 种是 Intel。lineorder 表有 6 亿行。每种机型开 3 台，每台跑 3 轮，共 21 台。**21 台机器的 13 条查询结果完全一致**（md5 全部相同），说明 Arm 和 x86 算出的结果一样。

| # | 结论 | 依据（比值 > 1 表示前者更好；括号内为 95% 置信区间） |
| --- | --- | --- |
| 1 | **从 r7i 换到 r8g，每查询成本降低 40%，单查询速度提高 52%。** | r8g 对 r7i：性价比 1.68×（1.65–1.70），单查询速度 1.52×（1.50–1.53），吞吐 1.49×（1.47–1.52） |
| 2 | **和最新一代 Intel 比，Graviton 每查询成本也低 21%–33%。** | r8g 对 r8i：性价比 1.49×（1.47–1.52）；m9g 对 m8i：1.49×（1.42–1.53）；m8g 对 m8i：1.26×（1.25–1.27） |
| 3 | **Graviton5 比 Graviton4 单查询速度高 33%，每查询成本再低 15%。** | m9g 对 m8g：单查询速度 1.33×（1.28–1.38），性价比 1.18×（1.13–1.22） |
| 4 | **在这个数据量下，内存容量比 CPU 代际更重要。** | 数据压缩后 35–40 GB。CPU 相同时，64 GiB 的 m 系列单查询耗时是 r 系列的 1.9–2.3 倍；r8g 的单查询速度是 m9g 的 1.73 倍（1.69–1.81） |
| 5 | **冷数据查询的耗时和 CPU 基本无关。** | 7 种机型冷数据 13 条查询合计都在 101–105 秒，最快和最慢相差 3%；热数据下相差 2.6 倍 |

**建议**：现在用 r7i 的 StarRocks BE 节点，换成 **r8g** 收益最确定：每查询成本降低 40%，单查询速度和吞吐都提高约 50%，而且不用改应用和 SQL。

![每查询成本](results/2026-12-05/fig/cost_per_query.png)

## 2. 术语和指标

| 术语 | 含义 |
| --- | --- |
| 单查询耗时 | 13 条 SSB 查询各自取延迟中位数，再相加，单位 ms。只有一个客户端，没有并发。 |
| 单查询速度（比值） | 两种机型单查询耗时的反比。1.52× 表示前者的耗时是后者的 1/1.52。 |
| 吞吐（QPS） | 并发测试中每秒成功完成的查询数。默认指 32 个并发（2 × vCPU）的结果。 |
| 每查询成本 | 每小时单价 ÷（32 并发 QPS × 3600），文中写成每千次查询的美元数。 |
| 性价比（比值） | 两种机型每查询成本的反比。1.68× 表示前者每次查询的花费是后者的 1/1.68，也就是低 40%。 |
| 热数据 / 冷数据 | 热数据：数据已经在内存缓存里（测试先热身）。冷数据：每条查询执行前都重启 StarRocks，并清空操作系统的页缓存。 |
| 95% 置信区间 | 按 3 台机器的差异估计的区间，计算方法见 5.3 节。区间越窄，结论越稳定。 |
| CV（变异系数） | 标准差 ÷ 均值，用来衡量波动大小。 |

## 3. 测试对象

本报告比较 Graviton 和 Intel 机型，分两组：内存优化型（r 系列，128 GiB）和通用型（m 系列，64 GiB），都是 4xlarge（16 vCPU）。

| 机型 | 处理器 | vCPU | 物理核 × 每核线程 | 内存 (GiB) | 按需 USD/h |
| --- | --- | --- | --- | --- | --- |
| r8g.4xlarge | AWS Graviton4 | 16 | 16 × 1 | 128 | 1.1370 |
| r8i.4xlarge | Intel Xeon 6（6975P-C） | 16 | 8 × 2 | 128 | 1.3406 |
| r7i.4xlarge | 第 4 代 Intel Xeon 可扩展（Platinum 8488C） | 16 | 8 × 2 | 128 | 1.2768 |
| m9g.4xlarge | AWS Graviton5 | 16 | 16 × 1 | 64 | 1.0110 |
| m8g.4xlarge | AWS Graviton4 | 16 | 16 × 1 | 64 | 0.9275 |
| m8i.4xlarge | Intel Xeon 6（6975P-C） | 16 | 8 × 2 | 64 | 1.0937 |
| m7i.4xlarge | 第 4 代 Intel Xeon 可扩展（Platinum 8488C） | 16 | 8 × 2 | 64 | 1.0416 |

- 处理器型号来自每台机器的 `lscpu`。物理核数和每核线程数来自 EC2 `describe-instance-types`：Intel 是 8 核 × 2 线程（超线程），Graviton 是 16 核 × 1 线程。
- 价格是 Linux 按需价，2026-12-05 取自 AWS 公开价格数据，没有考虑 Savings Plans 和预留实例。按需价格各地不同，机型之间的比值更有参考价值；评估时请用自己的价格重算每查询成本。官方价格以 [Amazon EC2 按需价格页](https://aws.amazon.com/ec2/pricing/on-demand/) 为准。
- 各代 Graviton 的区别见 [../graviton/](../graviton/)。

## 4. 测试负载：SSB SF100

SSB（Star Schema Benchmark）是常用的 OLAP 基准测试，由 TPC-H 改造为星型模型而来。SF（Scale Factor）是数据规模系数，SF100 的原始文本约 63 GB。

### 4.1 数据模型

1 张事实表 lineorder，加 4 张维度表。lineorder 通过 4 个外键分别关联 4 张维度表：

```text
                 customer (c_custkey)
                        │
supplier (s_suppkey) ── lineorder ── part (p_partkey)
                        │
                 dates (d_datekey)

lineorder.lo_custkey   → customer.c_custkey
lineorder.lo_suppkey   → supplier.s_suppkey
lineorder.lo_partkey   → part.p_partkey
lineorder.lo_orderdate → dates.d_datekey
```

### 4.2 表结构

| 表 | 类型 | 行数 | 列数 | 排序键 | 分桶 | 说明 |
| --- | --- | --- | --- | --- | --- | --- |
| lineorder | 事实表 | 600,037,902 | 17 | lo_orderkey | HASH(lo_orderkey)，48 桶 | 订单明细：数量、金额、折扣、收入、成本、税、日期 |
| customer | 维度表 | 3,000,000 | 8 | c_custkey | HASH(c_custkey)，12 桶 | 客户：城市、国家、地区、行业 |
| supplier | 维度表 | 200,000 | 7 | s_suppkey | HASH(s_suppkey)，12 桶 | 供应商：城市、国家、地区 |
| part | 维度表 | 1,400,000 | 9 | p_partkey | HASH(p_partkey)，12 桶 | 零件：厂商、类别、品牌、颜色、规格 |
| dates | 维度表 | 2,556 | 17 | d_datekey | HASH(d_datekey)，1 桶 | 日期：1992-01-01 到 1998-12-31，每天一行 |

- **行数**：lineorder 是每台机器导入后用 `count(*)` 查到的，21 台完全相同。4 张维度表的行数，是用同一版本的 ssb-dbgen 在 SF100 下单独生成后计数得到的，和 SSB 规范的公式一致：customer = SF × 30,000，supplier = SF × 2,000，part = 200,000 × (1 + ⌊log₂SF⌋)，dates 固定为 2,556 行。
- **存储**：lineorder 原始文本 62.7 GB；导入后每台机器 BE 的数据目录为 35–40 GB（StarRocks 默认压缩）。
- **表模型**：5 张表都是 Duplicate Key 模型（明细表，保留所有行，不做聚合或去重），单副本（`replication_num = 1`），没有分区。lineorder 的桶数取 3 × vCPU = 48。
- **字段类型**：键和数值字段是 `INT`，文本字段是 `VARCHAR`。完整的建表语句见附录 A。

### 4.3 查询

13 条标准 SSB 查询，分成 4 组。完整 SQL 见附录 B。

| 组 | 查询 | 关联的表 | 做什么 |
| --- | --- | --- | --- |
| Q1 | Q1.1–Q1.3 | lineorder + dates | 按日期（年、月或周）以及折扣、数量过滤，求折扣收入总和。结果只有 1 行。 |
| Q2 | Q2.1–Q2.3 | lineorder + dates + part + supplier | 按零件类别或品牌、供应商地区过滤，按年份和品牌分组求收入 |
| Q3 | Q3.1–Q3.4 | lineorder + customer + supplier + dates | 按客户和供应商的地区、国家、城市过滤，分组求收入。过滤条件从宽到窄，Q3.4 只看 1 个月 |
| Q4 | Q4.1–Q4.3 | 5 张表全部关联 | 求利润（收入 − 成本），按年份、国家、类别等维度分组 |

## 5. 方法

### 5.1 环境

- 21 台机器在同一个私有子网，同一天测试。
- 操作系统：Amazon Linux 2023 最新版（内核 6.18.65），x86 和 Arm 各用对应架构的镜像。
- 硬盘：每台都是 400 GB gp3 根盘，6000 IOPS，1000 MB/s。
- StarRocks：官方镜像 `starrocks/allin1-ubuntu:4.1.8`，同一个 tag 同时提供 x86 和 Arm 两种架构。单机部署（FE 和 BE 在同一台），存算一体。所有配置保持默认，没有针对某个架构调优。查询缓存（query cache，缓存查询中间结果）已关闭（`enable_query_cache = false`）。

### 5.2 测试流程

每台机器按同样的顺序自动执行，脚本是 [bench.sh](bench.sh)：

1. **生成数据**：每台机器用 ssb-dbgen 自己生成 SF100 数据，lineorder 拆成 16 个文件。这一步不计时。
2. **导入（计时）**：4 张维度表并行导入；然后 lineorder 的 16 个文件用 8 路并发 stream load 导入，记录 lineorder 的导入耗时。
3. **收集统计信息**：对 5 张表执行 `ANALYZE FULL TABLE`，让优化器拿到准确的统计信息。
4. **3 轮测试**，每轮包括：
   - **单查询延迟**：13 条查询依次执行。每条先跑 1 次热身，同时记下结果的 md5；再跑 5 次，取中位数。
   - **并发**：8、16、32 个客户端各跑 120 秒。每个客户端轮流执行 13 条查询，记录完成的查询数和延迟分位数。
5. **冷数据测试**：每条查询执行前都重启 StarRocks（清空 BE 的缓存），再清空操作系统的页缓存（`drop_caches`），然后执行 1 次。

### 5.3 统计方法

统计脚本是 [report.py](report.py)。

- **样本单位是机器**：每台机器的值 = 3 轮的平均值；每种机型的值 = 3 台机器的平均值。
- **置信区间**：机型均值的 95% 置信区间按 t 分布计算（n = 3，自由度 2）。
- **两两对比**：比值 = 两种机型均值之比（耗时、成本类指标取反比）。置信区间用 bootstrap 估计：在每种机型内对 3 台机器有放回重抽样，抽 20,000 次，随机种子固定。
- **稳定性**：分两层报告。轮间 CV 看同一台机器 3 轮之间的波动；机型内 CV 看同一机型 3 台机器之间的波动。
- **结果核对**：每台机器、每一轮、每条查询的结果都算 md5，并在所有机器之间比对。

## 6. 结果

### 6.1 单查询耗时（热数据）

| 机型 | 13 条查询合计 (ms) | 机型内 3 台之间的 CV | 单台 3 轮之间的 CV |
| --- | --- | --- | --- |
| r8g | 4,369 ± 36 | 0.3% | 1.4% |
| r8i | 5,336 ± 51 | 0.4% | 0.8% |
| r7i | 6,630 ± 139 | 0.8% | 0.8% |
| m9g | 7,571 ± 737 | 3.9% | 0.9% |
| m8g | 10,067 ± 398 | 1.6% | 1.0% |
| m8i | 10,079 ± 61 | 0.2% | 0.6% |
| m7i | 11,445 ± 1,815 | 6.4% | 0.8% |

`a ± b` 表示均值 ± 95% 置信区间的半宽。

- **测量稳定**：单台机器 3 轮之间的 CV 都不超过 1.4%。r 系列同一机型 3 台之间的 CV 不超过 0.8%。
- **m 系列台与台之间差异较大**：m7i 第 1 台比另外两台慢 11%，m9g 第 1 台慢 7%。m 系列的热数据放不进内存（见 6.5 节），查询要读 EBS，所以不同主机和存储路径的差异更容易显现出来。这也说明只测一台机器就下结论有风险。
- **逐条查询**（每条的数字见 DATA.md 第 5 节）：
  - r8g 对 r7i：13 条查询全部更快，每条查询的速度是 r7i 的 1.30–1.67 倍。
  - r8g 对 r8i：13 条全部更快，每条 1.02–1.36 倍。
  - m8g 对 m8i：合计耗时打平（1.00×）。其中 5 条（Q2.1、Q2.2、Q2.3、Q3.3、Q4.3）m8g 慢 4%–10%，其余 7 条 m8g 更快，Q4.2 持平。
  - Q3.4 是唯一一条 m9g（264 ms）比 r8g（332 ms）还快的查询。它只看 1 个月的数据，我们推测它用到的数据量小，64 GiB 内存也放得下，所以 Graviton5 更快的核心能完全发挥出来。

### 6.2 吞吐和并发

![QPS 随并发变化](results/2026-12-05/fig/qps_scaling.png)

| 机型 | QPS @8 | QPS @16 | QPS @32 | P95 延迟 @32 (ms) |
| --- | --- | --- | --- | --- |
| r8g | 2.91 | 2.74 | 2.88 | 38,008 |
| r8i | 2.33 | 2.25 | 2.28 | 46,608 |
| r7i | 1.95 | 1.86 | 1.93 | 43,414 |
| m9g | 2.47 | 2.41 | 2.48 | 41,931 |
| m8g | 1.91 | 1.80 | 1.93 | 47,128 |
| m8i | 1.76 | 1.68 | 1.80 | 42,944 |
| m7i | 1.52 | 1.46 | 1.63 | 36,898 |

- **吞吐在 8 个并发时已达到上限**：并发从 8 加到 16、32，各机型的 QPS 变化都在 12% 以内。多出来的并发只是在排队，所以 P95 延迟随并发数增加而上升。我们推测原因是 StarRocks 的 pipeline 引擎会把一条查询拆到所有核上并行执行，所以单机吞吐由 CPU 算力决定。这一点没有单独做 CPU 利用率剖析来验证。要提高吞吐，只能增加节点或换更快的机型。
- **P95 只能作为参考**：以 32 个客户端并发访问 16 vCPU 的机器时，P95 主要由排队时间决定，比较机型时以 QPS 为准。
- **没有失败**：所有并发档位的查询成功率都是 100%，没有内存超限之类的报错。

### 6.3 性价比

| 对比 | 单查询速度 | 吞吐 @32 | 性价比 | 每查询成本变化 |
| --- | --- | --- | --- | --- |
| r8g 对 r7i | 1.52×（1.50–1.53） | 1.49×（1.47–1.52） | **1.68×（1.65–1.70）** | −40% |
| r8g 对 r8i | 1.22×（1.22–1.23） | 1.27×（1.25–1.29） | **1.49×（1.47–1.52）** | −33% |
| m8g 对 m7i | 1.14×（1.08–1.22） | 1.18×（1.13–1.28） | 1.33×（1.27–1.44） | −25% |
| m8g 对 m8i | 1.00×（0.98–1.01） | 1.07×（1.06–1.08） | 1.26×（1.25–1.27） | −21% |
| m9g 对 m7i | 1.51×（1.42–1.62） | 1.52×（1.43–1.65） | **1.57×（1.47–1.70）** | −36% |
| m9g 对 m8i | 1.33×（1.27–1.36） | 1.38×（1.31–1.41） | **1.49×（1.42–1.53）** | −33% |
| m9g 对 m8g | 1.33×（1.28–1.38） | 1.29×（1.23–1.32） | 1.18×（1.13–1.22） | −15% |
| r8g 对 m9g | 1.73×（1.69–1.81） | 1.16×（1.12–1.21） | 1.04×（1.00–1.08） | 约 −3%，区间含 1.00，差异不显著 |

| 机型 | 每千次查询成本 (USD) |
| --- | --- |
| r8g | 0.110 ± 0.005 |
| m9g | 0.114 ± 0.012 |
| m8g | 0.134 ± 0.003 |
| r8i | 0.164 ± 0.003 |
| m8i | 0.169 ± 0.002 |
| m7i | 0.178 ± 0.032 |
| r7i | 0.184 ± 0.004 |

怎么理解这些数字：

- **Graviton 对 Intel**：同样 16 vCPU，Graviton 是 16 个物理核，Intel 是 8 个物理核、开启超线程后共 16 个线程。OLAP 的扫描和聚合会充分占用每个核的执行单元和缓存，超线程带来的提升有限，所以 Graviton 的实际算力更强。再加上 Graviton 单价低 3%–15%，两者的性价比差距因此进一步扩大。
- **代际**：Graviton5 比 Graviton4 单查询速度高 33%，单价只贵 9%。Intel 从 7i 到 8i，单查询速度提高 14%–24%，单价贵 5%。
- **r8g 和 m9g**：r8g 单查询更快（内存大），m9g 单价更低。算到每次查询上两者接近，差异不显著。数据能完整放进内存时，建议优先选择 r8g。

### 6.4 导入

| 机型 | lineorder 导入耗时 (s) | 吞吐 (MB/s) |
| --- | --- | --- |
| r8g | 73.9 ± 21.9 | 约 850 |
| r8i | 75.7 ± 17.4 | 约 830 |
| r7i | 86.6 ± 16.0 | 约 720 |
| m 系列（4 种） | 93.5–97.0 | 约 650–670 |

- r 系列同一机型 3 台之间的导入耗时差异较大，置信区间半宽是均值的 18%–30%，所以只能看大致排序：r8g 和 r8i 差不多，r7i 稍慢。按 bootstrap 区间，r8g 对 r8i 是 1.02×（0.90–1.18），差异不显著。
- m 系列 4 种机型都在 94–97 秒，和 CPU 无关。我们认为原因是内存小、页缓存不够用，导入速度受 EBS 写入限制。
- 维度表合计约 410 MB，导入只要 1–2 秒，不影响结论。

### 6.5 冷数据和内存

![冷热对比](results/2026-12-05/fig/warm_cold.png)

- **冷数据查询的耗时和 CPU 基本无关**：7 种机型冷数据 13 条查询合计都在 101–105 秒，最快和最慢只差 3%；热数据下相差 2.6 倍。冷数据查询的时间主要花在从 EBS 读数据（gp3，1000 MB/s）和重启后首次访问的元数据加载上，CPU 快慢几乎不影响结果。
- **m 系列装不下热数据**：BE 数据压缩后为 35–40 GB。m 系列有 64 GiB 内存，BE 进程本身还要占用一部分，剩下给页缓存的只有 20 多 GB。实测同一款 CPU，m 系列的单查询耗时是 r 系列的 1.9–2.3 倍（m8g 对 r8g 2.30 倍，m8i 对 r8i 1.89 倍）。
- **对选型的启示**：先保证热数据能放进内存（选 r 系列，或者增加节点），再比较 CPU。如果冷数据查询很多，提升存储性能（选带本地 NVMe 的 `d` 机型做缓存，或者提高 EBS 吞吐）比换 CPU 更有效。

## 7. 建议

1. **现在用 r7i 的 BE 节点，换成 r8g。** 每查询成本降低 40%，单查询速度和吞吐都提高约 50%，置信区间很窄（性价比 1.65–1.70×），21 台机器的结果全部一致。StarRocks 官方提供 Arm 镜像，不用改应用和 SQL。
2. **已经在用最新一代 Intel（r8i）的，换成 r8g 同样具有成本优势。** 每查询成本降低 33%。
3. **Graviton5 值得关注。** m9g 比 m8g 单查询速度高 33%，性价比高 18%。在数据量小、内存放得下的查询上，m9g 甚至比 r8g 更快（见 6.1 节 Q3.4）。
4. **这个数据量的 BE 不要用 m 系列。** 内存不够时，CPU 的优势大部分被 I/O 抵消了。
5. **上线前确认所需机型有足够的可用容量。** 大集群可以用 ODCR（按需容量预留）预留容量，或者准备几个可以互相替换的机型。
6. **同一个集群内统一架构。** 在同一个集群里混用 x86 和 Arm 的 BE，查询性能会受最慢节点的制约，排查问题也更难。可以按集群或按节点组逐步切换。

## 8. 局限

- **单节点**：FE 和 BE 在同一台机器上，没有节点之间的数据交换（shuffle）和网络开销。多节点集群的 join 会用到网络带宽，结论可能会变。
- **只测了 SSB**：SSB 是星型模型上的扫描和聚合。高并发点查、复杂 ETL、物化视图刷新、存算分离（shared-data）、数据湖外表这些场景都没有测。
- **默认配置**：没有针对任何架构调优（比如 `pipeline_dop`、内存参数），只用了官方镜像。不同的编译选项可能带来不同的结果。
- **样本量**：每种机型 3 台、每台 3 轮，都在同一个子网、同一天。置信区间只反映这些样本，不包括不同日期、不同底层主机或 Spot 实例的波动。
- **价格**：只用了按需价。用 Savings Plans 或预留实例时，各机型的折扣比例不同，性价比要重新计算（折扣见 [Savings Plans 价格页](https://aws.amazon.com/savingsplans/compute-pricing/)）。
- **冷数据测试**：每条查询前都重启 StarRocks，所以冷数据耗时里包含重启后首次访问的元数据开销。这个结果适合在机型之间横向比较，不能当作生产环境冷查询的绝对延迟。

## 9. 复现

```bash
cd starrocks
export AWS_REGION=<测试用的 Region> SUBNET_ID=<私有子网> SG_ID=<无入站规则的安全组> PROFILE=<只带 AmazonSSMManagedInstanceCore 的实例配置文件>
for rep in 1 2 3; do for t in r8g r7i r8i m9g m8g m7i m8i; do NAME=srbench-$t-$rep ./launch.sh $t.4xlarge; done; done
# 约 35–45 分钟后，用 status.sh 取回每台机器的 /root/srbench/res/summary.json，存成 results/<run>/<type>-<rep>.json
python3 report.py results/<run>      # 需要 matplotlib；生成 DATA.md、stats.json 和 fig/
aws ec2 terminate-instances --instance-ids ...
```

按本文的 21 台机器、每台约 45 分钟估算，按需费用约 $18（含 EBS）。

## 附录 A：建表语句

以下语句与 [bench.sh](bench.sh) 中执行的语句一致（lineorder 的 `BUCKETS` 在脚本中为 3 × vCPU，此处按 16 vCPU 计算，即 48）。

```sql
CREATE TABLE lineorder (
  lo_orderkey INT NOT NULL,
  lo_linenumber INT,
  lo_custkey INT,
  lo_partkey INT,
  lo_suppkey INT,
  lo_orderdate INT,
  lo_orderpriority VARCHAR(16),
  lo_shippriority INT,
  lo_quantity INT,
  lo_extendedprice INT,
  lo_ordtotalprice INT,
  lo_discount INT,
  lo_revenue INT,
  lo_supplycost INT,
  lo_tax INT,
  lo_commitdate INT,
  lo_shipmode VARCHAR(11)
)
DUPLICATE KEY(lo_orderkey)
DISTRIBUTED BY HASH(lo_orderkey) BUCKETS 48
PROPERTIES("replication_num"="1");

CREATE TABLE customer (
  c_custkey INT NOT NULL,
  c_name VARCHAR(26),
  c_address VARCHAR(41),
  c_city VARCHAR(11),
  c_nation VARCHAR(16),
  c_region VARCHAR(13),
  c_phone VARCHAR(16),
  c_mktsegment VARCHAR(11)
)
DUPLICATE KEY(c_custkey)
DISTRIBUTED BY HASH(c_custkey) BUCKETS 12
PROPERTIES("replication_num"="1");

CREATE TABLE supplier (
  s_suppkey INT NOT NULL,
  s_name VARCHAR(26),
  s_address VARCHAR(26),
  s_city VARCHAR(11),
  s_nation VARCHAR(16),
  s_region VARCHAR(13),
  s_phone VARCHAR(16)
)
DUPLICATE KEY(s_suppkey)
DISTRIBUTED BY HASH(s_suppkey) BUCKETS 12
PROPERTIES("replication_num"="1");

CREATE TABLE part (
  p_partkey INT NOT NULL,
  p_name VARCHAR(23),
  p_mfgr VARCHAR(7),
  p_category VARCHAR(8),
  p_brand VARCHAR(10),
  p_color VARCHAR(12),
  p_type VARCHAR(26),
  p_size INT,
  p_container VARCHAR(11)
)
DUPLICATE KEY(p_partkey)
DISTRIBUTED BY HASH(p_partkey) BUCKETS 12
PROPERTIES("replication_num"="1");

CREATE TABLE dates (
  d_datekey INT NOT NULL,
  d_date VARCHAR(20),
  d_dayofweek VARCHAR(10),
  d_month VARCHAR(11),
  d_year INT,
  d_yearmonthnum INT,
  d_yearmonth VARCHAR(9),
  d_daynuminweek INT,
  d_daynuminmonth INT,
  d_daynuminyear INT,
  d_monthnuminyear INT,
  d_weeknuminyear INT,
  d_sellingseason VARCHAR(14),
  d_lastdayinweekfl INT,
  d_lastdayinmonthfl INT,
  d_holidayfl INT,
  d_weekdayfl INT
)
DUPLICATE KEY(d_datekey)
DISTRIBUTED BY HASH(d_datekey) BUCKETS 1
PROPERTIES("replication_num"="1");
```

## 附录 B：13 条查询

从 [bench.sh](bench.sh) 原样提取。

**Q1.1**

```sql
select sum(lo_extendedprice*lo_discount) as revenue from lineorder, dates where lo_orderdate = d_datekey and d_year = 1993 and lo_discount between 1 and 3 and lo_quantity < 25;
```

**Q1.2**

```sql
select sum(lo_extendedprice*lo_discount) as revenue from lineorder, dates where lo_orderdate = d_datekey and d_yearmonthnum = 199401 and lo_discount between 4 and 6 and lo_quantity between 26 and 35;
```

**Q1.3**

```sql
select sum(lo_extendedprice*lo_discount) as revenue from lineorder, dates where lo_orderdate = d_datekey and d_weeknuminyear = 6 and d_year = 1994 and lo_discount between 5 and 7 and lo_quantity between 26 and 35;
```

**Q2.1**

```sql
select sum(lo_revenue), d_year, p_brand from lineorder, dates, part, supplier where lo_orderdate = d_datekey and lo_partkey = p_partkey and lo_suppkey = s_suppkey and p_category = 'MFGR#12' and s_region = 'AMERICA' group by d_year, p_brand order by d_year, p_brand;
```

**Q2.2**

```sql
select sum(lo_revenue), d_year, p_brand from lineorder, dates, part, supplier where lo_orderdate = d_datekey and lo_partkey = p_partkey and lo_suppkey = s_suppkey and p_brand between 'MFGR#2221' and 'MFGR#2228' and s_region = 'ASIA' group by d_year, p_brand order by d_year, p_brand;
```

**Q2.3**

```sql
select sum(lo_revenue), d_year, p_brand from lineorder, dates, part, supplier where lo_orderdate = d_datekey and lo_partkey = p_partkey and lo_suppkey = s_suppkey and p_brand = 'MFGR#2239' and s_region = 'EUROPE' group by d_year, p_brand order by d_year, p_brand;
```

**Q3.1**

```sql
select c_nation, s_nation, d_year, sum(lo_revenue) as revenue from customer, lineorder, supplier, dates where lo_custkey = c_custkey and lo_suppkey = s_suppkey and lo_orderdate = d_datekey and c_region = 'ASIA' and s_region = 'ASIA' and d_year >= 1992 and d_year <= 1997 group by c_nation, s_nation, d_year order by d_year asc, revenue desc;
```

**Q3.2**

```sql
select c_city, s_city, d_year, sum(lo_revenue) as revenue from customer, lineorder, supplier, dates where lo_custkey = c_custkey and lo_suppkey = s_suppkey and lo_orderdate = d_datekey and c_nation = 'UNITED STATES' and s_nation = 'UNITED STATES' and d_year >= 1992 and d_year <= 1997 group by c_city, s_city, d_year order by d_year asc, revenue desc;
```

**Q3.3**

```sql
select c_city, s_city, d_year, sum(lo_revenue) as revenue from customer, lineorder, supplier, dates where lo_custkey = c_custkey and lo_suppkey = s_suppkey and lo_orderdate = d_datekey and (c_city='UNITED KI1' or c_city='UNITED KI5') and (s_city='UNITED KI1' or s_city='UNITED KI5') and d_year >= 1992 and d_year <= 1997 group by c_city, s_city, d_year order by d_year asc, revenue desc;
```

**Q3.4**

```sql
select c_city, s_city, d_year, sum(lo_revenue) as revenue from customer, lineorder, supplier, dates where lo_custkey = c_custkey and lo_suppkey = s_suppkey and lo_orderdate = d_datekey and (c_city='UNITED KI1' or c_city='UNITED KI5') and (s_city='UNITED KI1' or s_city='UNITED KI5') and d_yearmonth = 'Dec1997' group by c_city, s_city, d_year order by d_year asc, revenue desc;
```

**Q4.1**

```sql
select d_year, c_nation, sum(lo_revenue - lo_supplycost) as profit from dates, customer, supplier, part, lineorder where lo_custkey = c_custkey and lo_suppkey = s_suppkey and lo_partkey = p_partkey and lo_orderdate = d_datekey and c_region = 'AMERICA' and s_region = 'AMERICA' and (p_mfgr = 'MFGR#1' or p_mfgr = 'MFGR#2') group by d_year, c_nation order by d_year, c_nation;
```

**Q4.2**

```sql
select d_year, s_nation, p_category, sum(lo_revenue - lo_supplycost) as profit from dates, customer, supplier, part, lineorder where lo_custkey = c_custkey and lo_suppkey = s_suppkey and lo_partkey = p_partkey and lo_orderdate = d_datekey and c_region = 'AMERICA' and s_region = 'AMERICA' and (d_year = 1997 or d_year = 1998) and (p_mfgr = 'MFGR#1' or p_mfgr = 'MFGR#2') group by d_year, s_nation, p_category order by d_year, s_nation, p_category;
```

**Q4.3**

```sql
select d_year, s_city, p_brand, sum(lo_revenue - lo_supplycost) as profit from dates, customer, supplier, part, lineorder where lo_custkey = c_custkey and lo_suppkey = s_suppkey and lo_partkey = p_partkey and lo_orderdate = d_datekey and s_nation = 'UNITED STATES' and (d_year = 1997 or d_year = 1998) and p_category = 'MFGR#14' group by d_year, s_city, p_brand order by d_year, s_city, p_brand;
```

## 附录 C：预测试

[results/2026-12-05-pre/](results/2026-12-05-pre/) 存放的是同一天早些时候所做预测试的结果：r8g、r7i、m8g、m7i、m9g 各 1 台，每台 1 轮。结果和正式测试基本一致。例如 r8g 相对 r7i 的单查询速度比，预测试是 1.54×，正式测试是 1.52×，说明结果可以复现。

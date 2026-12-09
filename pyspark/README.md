# PySpark 任务从 x86 迁移到 Graviton

本文说明 PySpark 任务从 x86 迁移到 AWS Graviton（arm64）的工作内容、依赖盘点方法、可用的 AWS 工具和常见问题，并附一组可复现的测试：5 个自编测试任务和 6 个 Spark 官方示例，在 Graviton4 和两代 Intel 机型上分别运行，核对结果并比较耗时和成本。

## 1. 结论

1. **多数 PySpark 任务无需修改代码即可迁移。** Spark 运行在 JVM 上，Java/Scala 部分与架构无关；常用 Python 库（numpy、pandas、pyarrow、scipy、scikit-learn）均提供 arm64 预编译包（wheel）。本次 11 个测试任务在 arm64 上全部一次运行成功；按 9 位有效数字比对，10 个任务的结果与 x86_64 完全一致，另 1 个任务的 AUC 指标相差 5.4×10⁻⁷（见 6.3 节）。
2. **工作量主要在依赖盘点。** 需要处理的是三类依赖：没有 arm64 wheel 的旧版本 Python 包、只带 x86_64 本地库的 jar、自行编译的 C/C++ 扩展和外部二进制程序。本仓库的 [check_deps.py](check_deps.py) 可以自动找出前两类。
3. **Spark 3.x 自带一个只支持 x86_64 的组件。** `leveldbjni-all-1.8.jar` 不含 arm64 本地库。Spark 3.5 外部 shuffle 服务的本地数据库默认使用 LevelDB（该数据库在独立部署模式下默认启用），在 arm64 上需改为 `spark.shuffle.service.db.backend=ROCKSDB`（详见 5.3 节）。
4. **性价比提升幅度取决于任务类型。** 在 5 个有实际计算量的任务上，m8g.2xlarge（Graviton4）比 m7i.2xlarge 合计快 13%，每轮成本低 21%；比 m8i.2xlarge（Intel Xeon 6）合计慢 5%，但单价低 15%，每轮成本低 11%。逐行 Python UDF 上 Graviton 优势最大（每轮成本比 m8i 低 32%）；只运行几秒的小任务主要耗时在启动，在 Graviton 上每次反而多 1–4 秒（见 6.3 节）。
5. **AWS 工具可以辅助盘点，但各有覆盖范围。** AWS 开源的 Porting Advisor for Graviton 能扫描源码和 jar，但它的 Python 检查依据一份固定名单。在本次样例的 4 个问题包中，它找出了 1 个；check_deps.py 找出了全部 4 个。建议两者配合使用（见第 4 节）。

## 2. 迁移难度的判断

| 任务特征 | 迁移难度 | 说明 |
| --- | --- | --- |
| 只用 DataFrame / Spark SQL | 低 | 全部在 JVM 中执行，换机型即可 |
| Python UDF、pandas UDF，依赖常用库 | 低 | 重新安装 arm64 版本的依赖即可 |
| 使用 Spark MLlib | 低 | 本地库（BLAS 等）随 Spark 发布，含 arm64 版本 |
| 依赖较旧版本的 Python 包 | 中 | 部分旧版本没有 arm64 wheel，需要升级版本或在 arm64 上编译 |
| 带自研 JNI 库或 C 扩展 | 中 | 需要用 arm64 重新编译 |
| 调用外部二进制程序、启动脚本下载 x86 软件 | 中 | 需要换成 arm64 版本 |
| 对浮点结果做逐位比对 | 需事先约定 | 不同架构的浮点运算顺序和数学库实现可能不同，末位可能有差异，应约定比对精度 |

## 3. 迁移步骤

```mermaid
flowchart LR
  A["1. 盘点依赖<br/>check_deps.py<br/>Porting Advisor"] --> B["2. 准备 arm64 环境<br/>EMR / EMR Serverless / EKS"]
  B --> C["3. 对比验证<br/>结果、耗时、成本"]
  C --> D["4. 分批切换<br/>保留 x86 用于回退"]
  C -. 结果不一致 .-> A
```

1. **盘点依赖**：对 `requirements.txt`、任务使用的 jar 和 Python 环境运行 [check_deps.py](check_deps.py)，必要时再运行 Porting Advisor for Graviton 扫描源码（见第 4 节）。
2. **准备 arm64 环境**：
   - Amazon EMR on EC2：把主节点、核心节点和任务节点的机型换成 Graviton 机型（例如 m8g、r8g）。
   - Amazon EMR Serverless：创建应用时指定 `--architecture ARM64`（[官方文档](https://docs.aws.amazon.com/emr/latest/EMR-Serverless-UserGuide/architecture.html)）。如果用打包好的 Python 虚拟环境，需要在 arm64 的 Amazon Linux 2023 环境中重新打包（[官方文档](https://docs.aws.amazon.com/emr/latest/EMR-Serverless-UserGuide/using-python.html)）。
   - Amazon EKS 或自建集群：使用同时提供 amd64 和 arm64 的多架构镜像。Spark 官方镜像 `apache/spark` 已提供两种架构。
3. **对比验证**：选取 2–3 个有代表性的任务，用同一份输入数据分别在 x86 和 Graviton 上运行，比对结果、耗时和成本。本目录的 [run.sh](run.sh) 和 [compare.py](compare.py) 可以直接用于这一步。
4. **分批切换**：按任务或按集群逐步切换，切换后的一段时间内保留 x86 环境用于回退。

## 4. 依赖盘点工具

### 4.1 可用的工具

- **[check_deps.py](check_deps.py)（本仓库）**：只依赖 Python 标准库。
  - `requirements` 子命令：逐个查询包索引中是否有 x86_64 和 aarch64 的预编译包，不安装任何软件。检查时按目标系统的 glibc 版本匹配全部 manylinux 平台标签；只按旧的 `manylinux2014` 标签检查会漏掉较新的 arm64 包（例如 confluent-kafka 2.1.0 的 arm64 包使用 `manylinux_2_28` 标签）。
  - `scan` 子命令：读取 jar、wheel、zip 和目录中每个本地库文件的 ELF 文件头，判断它是为哪种架构编译的，列出只有 x86_64 版本的包。
- **[Porting Advisor for Graviton](https://github.com/aws/porting-advisor-for-graviton)（AWS 开源）**：扫描源码树，检查 Python、Java、Go、C/C++ 等语言的已知不兼容写法和依赖版本，可在 x86 机器上运行，不向 AWS 发送数据。扫描 jar 中的本地方法需要安装 Java 和 Maven，并且工具所在目录必须可写（它要在本地编译 jar 扫描器）。
- **[AWS Transform custom](https://docs.aws.amazon.com/transform/latest/userguide/custom.html)（AWS 托管服务）**：支持“x86 → AWS Graviton”架构迁移模式。目前面向 Java 应用提供 Graviton 就绪评估和自动修复（[介绍文章](https://aws.amazon.com/blogs/devops/aws-graviton-support-for-java-in-aws-transform-continuous-modernization/)）。自动修复需要在 arm64 机器上运行，才能在目标架构上完成构建和测试。使用前需要在账号中开通该服务，本次未测试。
- **Arm MCP Server**：可在 AI 编码助手中检查镜像和代码的 arm64 兼容性，用法见本仓库的 [Kiro Power](../kiro-power/graviton-workload-migration/)。

### 4.2 实测对比

样例 [samples/legacy-job/requirements.txt](samples/legacy-job/requirements.txt) 模拟一个较旧的 PySpark 任务的依赖清单，其中 4 个包在 Python 3.10 下只有 x86_64 预编译包。

| 依赖 | 实际情况（Python 3.10） | check_deps.py | Porting Advisor v1.1.1 |
| --- | --- | --- | --- |
| ray==2.0.0 | 只有 x86_64；2.2.0 起提供 aarch64 | 找出 | 未找出 |
| confluent-kafka==2.0.2 | 只有 x86_64；2.1.0 起提供 aarch64 | 找出 | 未找出 |
| pymssql==2.2.8 | 只有 x86_64；2.2.11 起提供 aarch64 | 找出 | 未找出 |
| cryptography==3.0 | 只有 x86_64；3.1 起提供 aarch64 | 找出 | 找出，建议升级到 3.1 |
| numpy、pandas、pyarrow、scikit-learn、requests | 两种架构都有 | 通过 | 通过 |

对 Spark 3.5.10 自带的全部 jar（`/opt/spark/jars`），两个工具的结果如下（原始输出见 [results/2026-12-09/tools/](results/2026-12-09/tools/)）：

| jar | 实际情况 | check_deps.py | Porting Advisor v1.1.1（装有 Java + Maven） |
| --- | --- | --- | --- |
| leveldbjni-all-1.8.jar | 只有 x86_64 本地库，arm64 上无法加载（见 5.3 节） | 找出，并给出处理方法 | 找出 |
| jline-2.14.6.jar、scala-compiler-2.12.18.jar（jansi） | 只有 x86_64 本地库，用于交互式终端；在 arm64 上实测 spark-shell 可正常使用 | 找出，标为无需处理 | 找出 |
| netty-transport-classes-epoll 等 3 个 netty jar | 本地库放在按架构拆分的独立 jar 中，arm64 版本存在 | 判断为正常 | 报告为缺少 aarch64 库（误报） |
| hadoop-client-api、jpam、mesos | jar 中不含任何架构的本地库，运行时调用系统中另行安装的库，x86_64 上情况相同 | 不报告 | 报告为缺少 aarch64 库 |
| jackson-core、jackson-databind、jersey-common | — | 通过 | 扫描出错 |
| snappy-java、zstd-jni、lz4-java、rocksdbjni 等 | 含 aarch64 本地库 | 通过 | 通过 |

Porting Advisor 的 Python 检查依据一份内置名单（154 个包及其最低可用版本），名单外的包不会报告，所以它没有找出 ray、confluent-kafka 和 pymssql。对 jar，Porting Advisor 会报告所有“含本地方法但没有 aarch64 库”的 jar，其中包括本地库放在独立 jar 中的情况和本来就调用系统库的情况，需要逐个甄别。check_deps.py 检查 Python 包时直接查询包索引，不依赖名单；检查 jar 时只报告确实带有 x86_64 本地库而缺少 aarch64 版本的包；它不检查源码。建议先用 check_deps.py 检查依赖清单和 jar，再用 Porting Advisor 扫描源码。

## 5. 常见问题

### 5.1 Python 包没有 arm64 预编译包

pip 找不到对应架构的 wheel 时，会下载源码包并尝试在本机编译，可能因为缺少编译器或系统库而失败；即使编译成功，安装时间也会明显增加。处理方法依次为：升级到提供 aarch64 wheel 的版本；如果不能升级，在 arm64 环境中自行编译 wheel，存入内部包仓库。

### 5.2 jar 中只有 x86_64 的本地库

部分 jar 通过 JNI 调用本地库。如果 jar 中没有 aarch64 版本，在 arm64 上调用时会出现 `UnsatisfiedLinkError`。处理方法是升级到含 aarch64 本地库的版本，或者换用纯 Java 实现。

### 5.3 Spark 3.x 的 LevelDB

本次在 arm64 上用 Spark 3.5.10 自带的 jar 实测（[samples/leveldb/probe.py](samples/leveldb/probe.py)）：

- 打开 LevelDB 失败，报错为 `UnsatisfiedLinkError ... can't load AMD 64-bit .so on a AARCH64-bit platform`，且 JVM 随即退出。
- 打开 RocksDB 成功。

根据 [Spark 3.5 配置文档](https://spark.apache.org/docs/3.5.10/configuration.html)，外部 shuffle 服务本地数据库的后端由 `spark.shuffle.service.db.backend` 指定，默认值为 `LEVELDB`；文档注明，是否启用该数据库的参数 `spark.shuffle.service.db.enabled` 只对独立部署模式有效。History Server 的 `spark.history.store.hybridStore.diskBackend` 默认已是 `ROCKSDB`。

在 arm64 上使用独立部署模式的外部 shuffle 服务时，应设置下面的参数。自建 YARN 集群使用开源 Spark 3.x 的外部 shuffle 服务时，也建议检查这一项；本次没有测试 YARN 和 Amazon EMR 上的情况。

```properties
spark.shuffle.service.db.backend ROCKSDB
```

### 5.4 浮点结果的末位差异

不同架构的浮点运算顺序和数学库实现可能不同，计算结果的末位可能有差异。验证迁移结果时，应约定比对精度（例如保留 9 位有效数字），不宜要求逐位一致。本次测试同时记录“保留 9 位有效数字后是否一致”和“是否逐位一致”两项，见第 6 节。

### 5.5 其他

- EMR 引导操作（bootstrap action）和启动脚本中下载的软件，以及自定义 AMI 和容器镜像，都需要准备 arm64 版本。
- 用 Docker 镜像运行任务时，用 `docker manifest inspect <镜像>` 确认镜像包含 `arm64` 平台。
- 同一个集群内的节点应使用同一种架构，避免 Python 环境和本地库在不同节点上不一致。

## 6. 兼容性测试

### 6.1 测试任务

5 个自编任务覆盖 PySpark 的常见用法，6 个 Spark 官方示例原样运行（随 Spark 镜像发布，位于 `/opt/spark/examples/src/main/python`，只选用了不含随机数或固定了随机种子的示例）。

| 任务 | 内容 | 主要依赖 |
| --- | --- | --- |
| [etl](jobs/etl.py) | 生成事实表，关联维度表，窗口排名、分组聚合，写出并读回 Parquet（snappy、zstd） | 只用 JVM |
| [python_udf](jobs/python_udf.py) | 逐行 Python UDF：用正则、JSON、hashlib、urllib 解析日志 | Python 标准库 |
| [pandas_udf](jobs/pandas_udf.py) | 标量 pandas UDF；按组 `applyInPandas`，用 numpy 回归、scipy 统计 | pyarrow、pandas、numpy、scipy |
| [sklearn_infer](jobs/sklearn_infer.py) | 在 driver 上训练 scikit-learn 随机森林，广播后用 `mapInPandas` 批量推理 | scikit-learn |
| [ml_pipeline](jobs/ml_pipeline.py) | Spark MLlib：特征处理、逻辑回归、k-means、AUC 评估 | Spark MLlib（JVM） |
| 官方示例 | `ml/kmeans_example`、`ml/bisecting_k_means_example`、`ml/fpgrowth_example`、`ml/pca_example`、`ml/gaussian_mixture_example`、`sql/basic` | Spark |

每个自编任务输出一行 `RESULT <json>`。[run.sh](run.sh) 对其计算两个摘要：逐位摘要（原样输出）和取整摘要（所有浮点数保留 9 位有效数字）。官方示例比对排序后的标准输出。

### 6.2 环境

- Spark 3.5.10 官方镜像 `apache/spark:3.5.10-python3`（同一个 tag 提供 amd64 和 arm64），Python 3.10.12，OpenJDK 11。测试镜像在此基础上安装 [requirements-jobs.txt](requirements-jobs.txt) 中的库，见 [Dockerfile](Dockerfile)。
- 运行方式：`local[*]` 单机模式，driver 内存为机器内存的一半，除 shuffle 分区数固定为 32 外，其余配置保持默认。
- 机器：3 种 2xlarge 机型各 1 台，都是 8 vCPU、32 GiB 内存，操作系统为 Amazon Linux 2023，同一天测试。

| 机型 | 处理器 | 物理核 × 每核线程 | 按需 USD/h |
| --- | --- | --- | --- |
| m8g.2xlarge | AWS Graviton4 | 8 × 1 | 0.4638 |
| m8i.2xlarge | Intel Xeon 6（6975P-C） | 4 × 2 | 0.5468 |
| m7i.2xlarge | 第 4 代 Intel Xeon 可扩展（Platinum 8488C） | 4 × 2 | 0.5208 |

- 价格为 Linux 按需价，于 2026-12-09 取自 AWS 公开价格数据，各区域价格不同，以 [Amazon EC2 按需价格页](https://aws.amazon.com/ec2/pricing/on-demand/) 为准。
- 流程（[bench.sh](bench.sh)）：先以 `SCALE=1`（ETL 事实表 1,000 万行）运行一遍用于核对结果，再以 `SCALE=5`（5,000 万行）运行 3 轮用于计时。另外在一台 m9g.2xlarge（Graviton5）上以 `SCALE=1` 运行，结果一并参与核对；该机器上连续两次运行的结果逐位一致，说明测试任务本身不含随机数。

### 6.3 结果

完整数据见 [results/2026-12-09/DATA.md](results/2026-12-09/DATA.md)，可用 [report.py](report.py) 从原始数据重新生成。

**结果核对**（4 台机器：m8g、m9g、m8i、m7i）

| 任务 | 9 位有效数字一致 | 逐位一致 | 说明 |
| --- | --- | --- | --- |
| etl、python_udf、sklearn_infer | 是 | 是 | |
| pandas_udf | 是 | 否 | numpy/scipy 结果在 10⁻¹⁴ 量级上按架构分为两组 |
| ml_pipeline | 否 | 否 | 系数相差 10⁻¹⁴ 量级；AUC 为 0.99843822（arm64）和 0.99843876（x86_64），相对差 5.4×10⁻⁷ |
| 6 个官方示例 | 是 | 是 | |

- 不一致的数字都在最后几位。按 9 位有效数字比对，结果按架构分为两组：两台 arm64 机器之间一致，两台 x86_64 机器之间一致。
- AUC 的差异比系数大。我们推测原因是评估器先把预测概率分桶再计算 AUC，概率末位的微小差别使个别样本落入相邻的桶，差异因此放大。这一点没有单独验证。
- 末位差异不全来自架构：在同一台 m7i 上，ml_pipeline 的 3 轮计时运行出现了 2 种逐位结果；k-means 的代价值在 m8g 和 m7i 上相同，在 m8i 和 m9g 上相同。这是多线程求和的顺序不固定造成的。因此，核对迁移结果时应按约定精度比对，不宜要求逐位一致。

**耗时**（`SCALE=5`，3 轮均值 ± 标准差，单位秒；含 Spark 启动时间）

| 任务 | m8g（Graviton4） | m8i（Xeon 6） | m7i（第 4 代 Xeon） | m8g 对 m8i：速度 / 每轮成本 | m8g 对 m7i：速度 / 每轮成本 |
| --- | --- | --- | --- | --- | --- |
| etl | 47.6 ± 2.2 | 44.6 ± 1.3 | 51.7 ± 0.2 | 0.94× / −9% | 1.09× / −18% |
| python_udf | 24.5 ± 0.1 | 30.3 ± 0.1 | 36.4 ± 0.1 | 1.24× / −32% | 1.49× / −40% |
| pandas_udf | 18.5 ± 0.0 | 16.1 ± 0.3 | 18.2 ± 0.3 | 0.87× / −3% | 0.98× / −9% |
| sklearn_infer | 16.5 ± 0.1 | 14.0 ± 0.1 | 16.2 ± 1.2 | 0.85× / 0% | 0.98× / −9% |
| ml_pipeline | 41.5 ± 0.3 | 36.2 ± 0.7 | 45.3 ± 3.4 | 0.87× / −3% | 1.09× / −18% |
| **5 个自编任务合计** | **148.4** | **141.2** | **167.8** | **0.95× / −11%** | **1.13× / −21%** |
| 6 个官方示例合计 | 69.2 | 49.9 | 58.4 | 0.72× / +18% | 0.84× / +5% |

速度比 > 1 表示 m8g 更快；每轮成本（按需单价 × 耗时）的变化为负值表示 m8g 更便宜。

![各任务耗时](results/2026-12-09/fig/time_by_job.png)

![各任务每轮成本变化](results/2026-12-09/fig/cost_change.png)

上图为各任务耗时（越短越好，误差线为 3 轮的标准差），下图为 m8g 相对两种 Intel 机型的每轮成本变化（负值表示 m8g 更便宜）。两张图由 [report.py](report.py) 生成。

- **逐行 Python UDF 上 Graviton 优势最大**：python_udf 在 m8g 上比 m8i 快 24%，比 m7i 快 49%。这个任务的时间主要花在 8 个 Python worker 进程上，m8g 的 8 个 vCPU 都是物理核，Intel 机型是 4 个物理核开启超线程。
- **JVM 内计算和向量化 UDF 上 m8i 稍快**：在 etl、ml_pipeline、pandas_udf、sklearn_infer 上，m8g 的速度是 m8i 的 0.85–0.94 倍；由于 m8g 单价低 15%，每轮成本持平或更低。与上一代 m7i 相比，m8g 在这几项上持平或更快。
- **启动时间**：6 个官方示例的数据只有几行，耗时基本是 Spark 和 Python 的启动时间。m8g 上每次启动比 m8i 长约 3 秒，原因没有分析。在运行几分钟以上的批处理任务中，这部分影响很小。

## 7. 局限

- **样本量小。** 每种机型只测了 1 台、3 轮，数据规模为单机分钟级。表中的标准差只反映同一台机器上的轮间波动，不包括不同主机之间的差异。结论用于判断方向，正式选型应在客户自己的任务和数据规模上验证。
- **机型范围。** 只比较了 2xlarge 的 m 系列，没有测 Graviton5（m9g 只参与了结果核对）、更大规格和 r/c 系列。
- **单机模式。** 没有覆盖 YARN、Kubernetes 等集群模式下的节点间 shuffle 和网络传输。
- **单一 Spark 版本。** 只测了 Spark 3.5.10（Python 3.10、Java 11）。Spark 4.x 和其他 Python 版本没有测试，依赖盘点的结论随 Python 版本变化。
- **测试任务是示意性的。** 客户任务中的自研库、外部系统连接器和数据格式需要单独验证。

## 8. 复现

**在 EC2 上整批测试**（与本文相同的流程，每种机型 1 台，测试完成后自动取回结果并终止实例）：

```bash
export AWS_REGION=<测试用的 Region> SUBNET_ID=<私有子网> SG_ID=<无入站规则的安全组> PROFILE=<只带 AmazonSSMManagedInstanceCore 的实例配置文件>
python3 common/fleet.py --workload pyspark --id pysbench --types m8g.2xlarge,m8i.2xlarge,m7i.2xlarge --reps 1 --out pyspark/results/<日期>
# 把按需价格写入 pyspark/results/<日期>/prices.json，例如 {"m8g.2xlarge": 0.4638, ...}
python3 pyspark/report.py pyspark/results/<日期>      # 生成 DATA.md 和 stats.json
```

按本文的 3 台机器、每台约 20 分钟估算，按需费用不到 $1（含 EBS）。

**在任意一台机器上运行**（需要 Docker；每种架构的测试在该架构的机器上运行）：

```bash
cd pyspark
docker build -t pyspark-test .
docker run --rm -u root -e SCALE=1 -v $PWD:/w -w /w pyspark-test bash run.sh out/$(uname -m).json
python3 compare.py out/x86_64.json out/aarch64.json    # 两台机器的结果拷到一起后比对
```

**依赖盘点**（针对自己的任务）：

```bash
python3 check_deps.py requirements <你的 requirements.txt> --python 3.10 --glibc 2.34
python3 check_deps.py scan <jar 目录或 Python 环境目录>
```

## 9. 文件

```text
pyspark/
├── README.md                # 本文
├── check_deps.py            # 依赖盘点：Python 包和本地库的架构检查
├── Dockerfile               # 测试镜像：Spark 官方镜像 + 测试任务用到的 Python 库
├── requirements-jobs.txt    # 测试任务的 Python 依赖（固定版本）
├── run.sh / summarize.py    # 运行全部测试任务，输出耗时和结果摘要
├── compare.py               # 比对两台机器的结果
├── bench.sh / launch.sh / status.sh  # 在 EC2 测试机上运行（配合 ../common/）
├── report.py                # 从 results/<日期>/ 生成 DATA.md 和 stats.json
├── jobs/                    # 5 个自编测试任务
├── samples/legacy-job/      # 依赖盘点的样例（含 4 个没有 arm64 包的依赖）
├── samples/leveldb/         # LevelDB / RocksDB 本地库加载测试
└── results/2026-12-09/      # 本次测试的原始结果、数据表和工具输出
```

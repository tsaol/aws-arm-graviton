# ClickHouse on Graviton：ClickBench 实测

## 测什么

- **软件**：ClickHouse 26.8（LTS），官方镜像 `clickhouse/clickhouse-server:26.8.56.12`（同一个 tag 同时提供 x86 和 Arm 两种架构），单机部署，默认配置。
- **数据和查询**：[ClickBench](https://github.com/ClickHouse/ClickBench) 的 `hits` 表（99,997,497 行，100 个 parquet 文件）和 43 条标准查询。建表语句和查询在测试时从 ClickBench 固定版本（commit `3f6d4ec`）下载并校验 sha256；ClickBench 采用 CC BY-NC-SA 4.0 许可，因此本仓库不收录这两个文件。
- **机型**（每种 3 台，每台 3 轮）：
  - 4xlarge（16 vCPU）和 8xlarge（32 vCPU）两种规格；
  - 内存优化：r8g（Graviton4）、r8i、r7i（Intel）；
  - 通用：m9g（Graviton5）、m8g（Graviton4）、m8i、m7i（Intel）。
- **硬盘**：都是 400 GB gp3，6000 IOPS，1000 MB/s。
- **测试步骤**（全部写在 `bench.sh` 里）：下载数据 → 导入并等待后台合并完成 → 3 轮 ×（43 条查询各跑 5 次 + vCPU/2、vCPU、2×vCPU 三档并发各 120 秒）→ 冷数据测试。

## 结果

**正式报告：[REPORT.md](REPORT.md)**（42 台机器，含方法、置信区间、图表、建议和局限说明）。

| 对比（同规格） | 4xlarge 性价比 | 8xlarge 性价比 | 每查询成本 |
| --- | --- | --- | --- |
| **r8g 对 r7i** | 1.85× | 1.89× | **−46% / −47%** |
| r8g 对 r8i（最新一代 Intel） | 1.80× | 1.91× | −44% / −48% |
| m8g 对 m8i | 1.67× | 1.84× | −40% / −46% |
| m9g 对 m8g（Graviton5 对 Graviton4） | 1.02× | 0.72× | 差异不显著 / +39% |

- 比值 > 1 表示前者更好，置信区间见报告。成本按 2026-12-06 的 Linux 按需价计算，官方价格以 [Amazon EC2 按需价格页](https://aws.amazon.com/ec2/pricing/on-demand/) 为准。
- 结论：从 Intel 换到 Graviton4，每查询成本降低 40%–48%。数据能放进内存时，m8g 与 r8g 速度相同、每查询成本低 18%；但并发超过 vCPU 数时 m 系列有 4%–8% 的查询失败。m9g.8xlarge 在大哈希表查询上变慢，原因未验证。

数据目录：[results/2026-12-06/](results/2026-12-06/)，14 种机型 × 3 台 × 3 轮，包括 DATA.md、stats.json 和 fig/。

## 怎么复现

```bash
export AWS_REGION=<测试用的 Region>
export SUBNET_ID=<私有子网>  SG_ID=<无入站规则的 SG>  PROFILE=<只带 AmazonSSMManagedInstanceCore 的实例配置文件>
python3 ../common/fleet.py --workload . --id chbench --reps 3 --out results/<日期> \
  --types r8g.4xlarge,r8i.4xlarge,r7i.4xlarge,m9g.4xlarge,m8g.4xlarge,m8i.4xlarge,m7i.4xlarge,r8g.8xlarge,r8i.8xlarge,r7i.8xlarge,m9g.8xlarge,m8g.8xlarge,m8i.8xlarge,m7i.8xlarge
pip install -r requirements.txt && python3 report.py results/<日期>   # 生成 DATA.md、stats.json 和 fig/（需要先放好 prices.json）
```

单台测试可以用 `./launch.sh <机型>` 和 `./status.sh <实例 ID>`；实际工作由 [../common/](../common/) 中的同名脚本完成。

如需在本机先小规模试运行（需要 docker）：

```bash
sudo env PARTS=2 ROUNDS=1 RUNS=2 DUR=10 CONC_LIST="2 4" SKIP_PKG=1 WORK=$PWD/work bash bench.sh
```

## 注意事项

- **查询走 HTTP 接口**：`bench.sh` 用 curl 访问 8123 端口并以 curl 的总耗时计时，避免每次启动客户端进程带来的额外开销。
- **导入后等待合并**：数据导入后，ClickHouse 会在后台继续合并数据分片。`bench.sh` 等到 `system.merges` 为空后再开始测量，保证所有机器在相同状态下测试。
- **结果核对**：部分查询的 `ORDER BY ... LIMIT` 截断位置落在排序键相同的并列行之间，返回其中哪几行在不同机器、甚至同一台机器的不同轮次之间都会变化。`report.py` 把查询分为四类统计：结果完全一致的、行排序后一致的、只有并列行不同（排序键的值一致）的，以及不一致的。

# StarRocks on Graviton：SSB SF100 实测

## 测什么

- **软件**：StarRocks 4.1.8，官方镜像 `starrocks/allin1-ubuntu:4.1.8`（同一个 tag 同时提供 x86 和 Arm 两种架构），单机 FE + BE，存算一体。
- **数据**：SSB SF100，用 [ssb-dbgen](https://github.com/electrum/ssb-dbgen) 生成。1 张事实表 lineorder（600,037,902 行）加 4 张维度表，表结构见报告第 4 节。
- **机型**（都是 16 vCPU，每种 3 台）：
  - 内存优化（128 GiB）：r8g（Graviton4）、r8i、r7i（Intel）
  - 通用（64 GiB）：m9g（Graviton5）、m8g（Graviton4）、m8i、m7i（Intel）
- **硬盘**：都是 400 GB gp3，6000 IOPS，1000 MB/s。
- **测试步骤**（全部写在 `bench.sh` 里）：导入 → `ANALYZE` → 3 轮 ×（13 条查询各跑 5 次 + 8/16/32 并发各 120 秒）→ 冷数据测试。方法细节见报告第 5 节。

## 结果

**正式报告：[REPORT.md](REPORT.md)**（21 台机器，含表结构、方法、置信区间、图表、建议和局限说明）。

**常见问题：[FAQ.md](FAQ.md)**（操作系统选择、AVX2、多节点和存算分离、混合部署、折扣价格等）。

| 对比 | 单查询速度 | 性价比 | 每查询成本 |
| --- | --- | --- | --- |
| **r8g 对 r7i** | 1.52× | 1.68× | **−40%** |
| r8g 对 r8i（最新一代 Intel） | 1.22× | 1.49× | −33% |
| m9g 对 m7i | 1.51× | 1.57× | −36% |
| m9g 对 m8g（Graviton5 对 Graviton4） | 1.33× | 1.18× | −15% |

- 比值 > 1 表示前者更好，置信区间见报告。成本按 2026-12-05 的 Linux 按需价计算，官方价格以 [Amazon EC2 按需价格页](https://aws.amazon.com/ec2/pricing/on-demand/) 为准。21 台机器的查询结果 md5 全部一致。
- 结论：从 r7i 换到 r8g，每查询成本降低 40%。BE 应选用 r 系列，因为 m 系列只有 64 GiB 内存，容纳不下热数据。

数据目录：

- [results/2026-12-05/](results/2026-12-05/)：正式测试，7 种机型 × 3 台 × 3 轮，包括 DATA.md、stats.json 和 fig/。
- [results/2026-12-05-pre/](results/2026-12-05-pre/)：预测试，5 种机型 × 1 台 × 1 轮，旧格式（schema 1），用 `summarize.py` 汇总。

## 怎么复现

```bash
export AWS_REGION=<测试用的 Region>
export SUBNET_ID=<私有子网>  SG_ID=<无入站规则的 SG>  PROFILE=<只带 AmazonSSMManagedInstanceCore 的实例配置文件>
./launch.sh r8g.4xlarge
./launch.sh r7i.4xlarge
./status.sh i-xxx i-yyy            # 看进度（约 35–45 分钟跑完）
SUMMARY=1 ./status.sh i-xxx i-yyy  # 跑完后看 summary.json，存成 results/<日期>/<机型>-<序号>.json（如 r8g.4xlarge-1.json）
pip install -r requirements.txt && python3 report.py results/<日期>   # 生成 DATA.md、stats.json 和 fig/
aws ec2 terminate-instances --instance-ids i-xxx i-yyy   # 测完一定要终止（自动停机后 EBS 仍然收费）
```

`launch.sh` 和 `status.sh` 只设置 StarRocks 的测试参数，实际工作由 [../common/](../common/) 中的同名脚本完成。`launch.sh` 把测试注册成开机自动运行的 systemd 服务。机器重启后会自动继续运行，并跳过已生成的数据；`summary.json` 生成后，测试不再运行。

如需在本机先小规模试运行（需要 docker、gcc、make、mysql 客户端）：

```bash
sudo env SF=1 CHUNKS=4 CONC_LIST=4 DUR=30 RUNS=2 SKIP_PKG=1 WORK=$PWD/work bash bench.sh
```

## 注意事项

- **stream load 的 label**：只能用 `[-\w]`，不能带点号（`date.tbl` 会报 `Label format error`）。
- **dbgen 的行尾 `|`**：ssb-dbgen 每行末尾会多一个 `|`，导入前要先去掉。这一步不计入导入时间。
- **gcc 10 以上编译 ssb-dbgen**：要加 `-fcommon`。

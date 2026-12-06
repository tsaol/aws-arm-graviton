# 新增一个工作负载实测

以 [starrocks/](../starrocks/) 为样例。新目录按下面的结构组织，测试方法遵循 [实测方法](methodology.md)。

## 1. 目录结构

```text
<workload>/
├── README.md        # 测什么、结果摘要、复现步骤、注意事项
├── REPORT.md        # 正式报告（结构见第 3 节）
├── bench.sh         # 在测试机上执行的全部步骤
├── summary.py       # 把原始输出汇总成 res/summary.json（可选，也可以写在 bench.sh 里）
├── launch.sh        # 调用 ../common/launch.sh，设置 ID、FILES、BENCH_ENV
├── status.sh        # 调用 ../common/status.sh
├── report.py        # 从 results/<日期>/ 生成 DATA.md、stats.json 和 fig/
├── requirements.txt # report.py 需要的 Python 包
└── results/<日期>/  # 每台机器一个 <机型>-<序号>.json，以及 prices.json、DATA.md、stats.json、fig/
```

## 2. bench.sh 的约定

`common/launch.sh` 会把 `FILES` 列出的文件写到测试机的 `/root/$ID/`，并注册成开机自动运行的 systemd 服务。`bench.sh` 需要满足：

- 以 root 身份在 `/root/$ID` 中运行，环境变量来自 `BENCH_ENV`，另有 `WORK=/root/$ID`。
- 进度写入 `progress.log`（`status.sh` 读取最后 3 行），全部完成后写出 `res/summary.json`。
- 可以重复执行：机器重启后服务会再次启动 `bench.sh`，已完成的步骤（例如数据生成）应跳过；`res/summary.json` 存在时服务不再执行。
- `summary.json` 至少包含 `schema`、`instance_type`、`arch`、`cpu`、`kernel`、软件版本，以及每轮的测量值和结果校验值。
- user-data 压缩后不能超过 16 KB，`launch.sh` 会检查。

`launch.sh` 样例（StarRocks）：

```bash
ID=srbench FILES="bench.sh summary.py" \
BENCH_ENV="SF=$SF CHUNKS=16 CONC_LIST=\"$CONC_LIST\" DUR=$DUR RUNS=$RUNS ROUNDS=$ROUNDS TAG=$TAG" \
  exec "$HERE/../common/launch.sh" "$HERE" "$1"
```

调试时可以用 `PRINT_USERDATA=1` 查看生成的 user-data，用 `DRY_RUN=1` 只检查参数和权限、不创建实例。

整批测试用 [common/fleet.py](../common/fleet.py) 执行：它按机型和台数启动全部实例（遇到配额或容量不足时等待后重试），通过 SSM 查看进度，测试完成后取回 `res/summary.json` 并终止实例。测试中途退出的实例会被标记出来并保留，供排查后手动终止。

```bash
python3 common/fleet.py --workload <workload> --id <ID> --types m8g.4xlarge,m7i.4xlarge --reps 3 --out <workload>/results/<日期>
```

## 3. 报告结构

`REPORT.md` 按以下章节编写，用语为正式的书面语：

1. **摘要**：3–5 条结论，每条附比值和 95% 置信区间，再给出一条建议。
2. **术语和指标**：报告中用到的每个指标的定义和计算方法。
3. **测试对象**：机型、处理器、vCPU、物理核 × 每核线程、内存、按需单价和取价日期。
4. **测试负载**：数据模型、表结构（行数、列数、键、分区或分桶）、查询或任务列表。
5. **方法**：环境、测试流程、统计方法；与 [实测方法](methodology.md) 不同之处要写明。
6. **结果**：单次延迟、吞吐和并发、性价比、导入、冷数据等，每张表说明 `±` 的含义。
7. **建议**。
8. **局限**：没有覆盖的场景和配置。
9. **复现**：命令和预计费用。
10. **附录**：完整的建表语句和查询。

## 4. 发布前检查

- [ ] 所有机型的结果校验值一致。
- [ ] 报告中的数字都能用 `report.py` 从 `results/` 重新算出。
- [ ] 中文按报告体例检查过一遍（书面语，不用口语）。
- [ ] 没有账号、子网、安全组、实例 ID、IP 等环境信息（可运行 `tools/check.sh` 检查）。
- [ ] 在根目录 [README.md](../README.md) 的表格中加上新目录和简要结论。
- [ ] 测试机已全部终止。

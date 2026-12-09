# 数据表：2026-12-09

- 机器：3 台计时（每台 3 轮，规模 SCALE=5），结果核对另用 SCALE=1，另加 1 份其他机器的核对结果。
- 耗时为每个任务从 spark-submit 启动到退出的时间（含 JVM 启动，约 5 秒），`a ± b` 为 3 轮的均值 ± 标准差。

## 1. 机器

| 机型 | 架构 | 处理器 | vCPU | Spark / Python / Java | 按需 USD/h |
| --- | --- | --- | --- | --- | --- |
| m8g.2xlarge | aarch64 | AWS Graviton4 | 8 | 3.5.10 / 3.10.12 / 11.0.33 | 0.4638 |
| m7i.2xlarge | x86_64 | Intel(R) Xeon(R) Platinum 8488C | 8 | 3.5.10 / 3.10.12 / 11.0.33 | 0.5208 |
| m8i.2xlarge | x86_64 | Intel(R) Xeon(R) 6975P-C | 8 | 3.5.10 / 3.10.12 / 11.0.33 | 0.5468 |

## 2. 结果核对

| 任务 | 9 位有效数字一致 | 逐位一致 | 最大相对差异 |
| --- | --- | --- | --- |
| etl | 是 | 是 | 0 |
| python_udf | 是 | 是 | 0 |
| pandas_udf | 是 | 否 | 3.6e-14 |
| sklearn_infer | 是 | 是 | 0 |
| ml_pipeline | **否** | 否 | 5.4e-07 |
| example:ml/kmeans_example.py | 是 | 是 | — |
| example:ml/bisecting_k_means_example.py | 是 | 是 | — |
| example:ml/fpgrowth_example.py | 是 | 是 | — |
| example:ml/pca_example.py | 是 | 是 | — |
| example:ml/gaussian_mixture_example.py | 是 | 是 | — |
| example:sql/basic.py | 是 | 是 | — |

核对的机器：m8g.2xlarge, m7i.2xlarge, m8i.2xlarge, m9g.2xlarge-local。

## 3. 耗时 (s)

| 任务 | m8g.2xlarge | m7i.2xlarge | m8i.2xlarge |
| --- | --- | --- | --- |
| etl | 47.6 ± 2.2 | 51.7 ± 0.2 | 44.6 ± 1.3 |
| python_udf | 24.5 ± 0.1 | 36.4 ± 0.1 | 30.3 ± 0.1 |
| pandas_udf | 18.5 ± 0.0 | 18.2 ± 0.3 | 16.1 ± 0.3 |
| sklearn_infer | 16.5 ± 0.1 | 16.2 ± 1.2 | 14.0 ± 0.1 |
| ml_pipeline | 41.5 ± 0.3 | 45.3 ± 3.4 | 36.2 ± 0.7 |
| example:ml/kmeans_example.py | 10.9 ± 0.1 | 9.2 ± 0.5 | 7.6 ± 0.0 |
| example:ml/bisecting_k_means_example.py | 11.5 ± 0.1 | 9.3 ± 0.5 | 8.1 ± 0.0 |
| example:ml/fpgrowth_example.py | 11.1 ± 0.0 | 9.7 ± 0.6 | 8.4 ± 0.1 |
| example:ml/pca_example.py | 12.4 ± 0.1 | 10.9 ± 0.7 | 9.3 ± 0.1 |
| example:ml/gaussian_mixture_example.py | 11.8 ± 0.3 | 9.5 ± 0.7 | 8.1 ± 0.1 |
| example:sql/basic.py | 11.5 ± 0.1 | 9.9 ± 0.8 | 8.4 ± 0.2 |
| 合计 | 217.6 ± 1.8 | 226.2 ± 8.2 | 191.1 ± 1.0 |

失败次数：m8g.2xlarge 0，m7i.2xlarge 0，m8i.2xlarge 0。有失败任务的轮次不计入合计。

## 4. 对比（比值 > 1 表示前者更好）

| 对比 | 合计耗时比（速度） | 每轮成本比（性价比） | 每轮成本变化 | 逐任务速度比范围 |
| --- | --- | --- | --- | --- |
| m8g.2xlarge 对 m7i.2xlarge | 1.04× | 1.17× | -14% | 0.81–1.49× |
| m8g.2xlarge 对 m8i.2xlarge | 0.88× | 1.04× | -3% | 0.69–1.24× |

## 5. 每轮成本（USD，按需价 × 合计耗时）

| 机型 | 每轮成本 |
| --- | --- |
| m8g.2xlarge | 0.0280 |
| m7i.2xlarge | 0.0327 |
| m8i.2xlarge | 0.0290 |

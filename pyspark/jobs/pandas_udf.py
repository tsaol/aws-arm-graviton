"""Vectorized UDFs over Arrow: a scalar pandas_udf with numpy, and grouped applyInPandas
with numpy.linalg and scipy.stats. Needs pyarrow, pandas, numpy, scipy on every executor."""
import numpy as np, pandas as pd
from scipy import stats
from pyspark.sql import functions as F
from common import SCALE, spark, emit

s = spark("pandas_udf")
n = int(5_000_000 * SCALE)
df = (s.range(n).withColumn("g", F.col("id") % 200)
      .withColumn("x", (F.abs(F.xxhash64("id", F.lit(1))) % 10_000) / 100.0)
      .withColumn("y", F.col("x") * (F.col("g") % 7 + 1) + (F.abs(F.xxhash64("id", F.lit(2))) % 1000) / 1000.0))


@F.pandas_udf("double")
def feat(x: pd.Series) -> pd.Series:
    return np.log1p(x) * np.sqrt(x + 1.0)


def fit(pdf: pd.DataFrame) -> pd.DataFrame:
    pdf = pdf.sort_values("id")
    a = np.vstack([pdf.x.values, np.ones(len(pdf))]).T
    slope, icpt = np.linalg.lstsq(a, pdf.y.values, rcond=None)[0]
    return pd.DataFrame({"g": [pdf.g.iloc[0]], "n": [len(pdf)], "slope": [slope], "icpt": [icpt],
                         "skew": [stats.skew(pdf.y.values)], "p90": [np.percentile(pdf.y.values, 90)]})


f = df.select(F.sum(feat("x")).alias("s")).first()["s"]
g = df.groupBy("g").applyInPandas(fit, "g long, n long, slope double, icpt double, skew double, p90 double").orderBy("g")
emit({"feat_sum": f, "groups": g.collect()})

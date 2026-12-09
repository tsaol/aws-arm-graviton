"""Batch inference: train a scikit-learn model on the driver (fixed seed), broadcast it,
score a Spark DataFrame with mapInPandas. Typical "model in a UDF" pattern."""
import numpy as np, pandas as pd
from sklearn.datasets import make_classification
from sklearn.ensemble import RandomForestClassifier
from pyspark.sql import functions as F
from common import SCALE, spark, emit

s = spark("sklearn_infer")
X, y = make_classification(n_samples=20_000, n_features=8, n_informative=5, random_state=0)
model = RandomForestClassifier(n_estimators=50, max_depth=8, random_state=0, n_jobs=1).fit(X, y)
bm = s.sparkContext.broadcast(model)
n = int(2_000_000 * SCALE)
cols = [f"f{i}" for i in range(8)]
df = s.range(n).select("id", *[((F.abs(F.xxhash64("id", F.lit(i))) % 20_000) / 5_000.0 - 2.0).alias(c)
                               for i, c in enumerate(cols)])


def score(it):
    m = bm.value
    for pdf in it:
        p = m.predict_proba(pdf[cols].values)[:, 1]
        yield pd.DataFrame({"id": pdf["id"], "p": p, "label": (p >= 0.5).astype("int32")})


r = df.mapInPandas(score, "id long, p double, label int")
emit({"train_acc": model.score(X, y),
      "by_label": r.groupBy("label").agg(F.count("*").alias("n"), F.sum("p").alias("p")).orderBy("label").collect()})

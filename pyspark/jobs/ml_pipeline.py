"""Spark MLlib (runs in the JVM): feature pipeline, logistic regression, k-means, evaluator.
Linear algebra goes through Spark's BLAS layer, so this checks JVM-side numerics on both architectures."""
from pyspark.ml import Pipeline
from pyspark.ml.classification import LogisticRegression
from pyspark.ml.clustering import KMeans
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from pyspark.ml.feature import StandardScaler, VectorAssembler
from pyspark.sql import functions as F
from common import SCALE, spark, emit

s = spark("ml_pipeline")
n = int(1_000_000 * SCALE)
cols = [f"f{i}" for i in range(6)]
df = s.range(n).select("id", *[((F.abs(F.xxhash64("id", F.lit(i))) % 10_000) / 1_000.0).alias(c) for i, c in enumerate(cols)])
df = df.withColumn("label", ((F.col("f0") * 0.8 - F.col("f1") * 0.5 + F.col("f2") * 0.3 + (F.col("id") % 7) * 0.1) > 3.2).cast("double"))
pipe = Pipeline(stages=[VectorAssembler(inputCols=cols, outputCol="raw"), StandardScaler(inputCol="raw", outputCol="features"),
                        LogisticRegression(maxIter=20, regParam=0.01)])
m = pipe.fit(df)
lr = m.stages[-1]
auc = BinaryClassificationEvaluator().evaluate(m.transform(df))
km = KMeans(k=4, seed=1, maxIter=20, featuresCol="features").fit(m.transform(df).select("features"))
emit({"coef": lr.coefficients, "icpt": lr.intercept, "auc": auc,
      "centers": sorted([list(map(float, c)) for c in km.clusterCenters()]), "cost": km.summary.trainingCost})

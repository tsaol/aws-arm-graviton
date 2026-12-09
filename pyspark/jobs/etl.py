"""DataFrame ETL: generate a fact table, join a dimension, window ranking, aggregation,
write Parquet (snappy and zstd) and read it back. Runs almost entirely in the JVM."""
import os, shutil, tempfile
from pyspark.sql import functions as F, Window
from common import SCALE, spark, emit

s = spark("etl")
n = int(10_000_000 * SCALE)
h = lambda seed: F.abs(F.xxhash64(F.col("id"), F.lit(seed)))
orders = (s.range(n)
          .withColumn("cust", h(1) % 100_000)
          .withColumn("amount", (h(2) % 1_000_000) / 100.0)
          .withColumn("qty", (h(3) % 20 + 1).cast("int"))
          .withColumn("day", F.date_add(F.lit("2026-01-01").cast("date"), (h(4) % 365).cast("int"))))
cust = (s.range(100_000).withColumnRenamed("id", "cust")
        .withColumn("region", F.element_at(F.array(*[F.lit(r) for r in ["east", "west", "north", "south", "central"]]),
                                           (F.col("cust") % 5 + 1).cast("int")))
        .withColumn("tier", F.when(F.col("cust") % 10 == 0, "gold").otherwise("std")))
j = orders.join(F.broadcast(cust), "cust").where(F.col("qty") > 2)
w = Window.partitionBy("cust").orderBy(F.col("amount").desc(), F.col("id"))
top = j.withColumn("rk", F.row_number().over(w)).where("rk <= 3")
agg = (j.groupBy("region", "tier", F.month("day").alias("m"))
       .agg(F.count("*").alias("n"), F.sum("amount").alias("sum_amount"), F.round(F.avg("qty"), 6).alias("avg_qty"),
            F.approx_count_distinct("cust").alias("ucust")).orderBy("region", "tier", "m"))
out = tempfile.mkdtemp(prefix="etl_")
files = {}
for codec in ["snappy", "zstd"]:
    p = os.path.join(out, codec)
    j.write.option("compression", codec).parquet(p)
    back = s.read.parquet(p)
    files[codec] = back.agg(F.count("*"), F.sum("amount"), F.sum("qty")).first()
shutil.rmtree(out)
emit({"agg": agg.collect(), "top_rows": top.count(),
      "top_sum": top.agg(F.sum("amount")).first()[0], "parquet": files})

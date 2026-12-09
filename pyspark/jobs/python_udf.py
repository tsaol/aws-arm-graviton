"""Row-at-a-time Python UDFs (no native libraries): regex, json, hashlib, urllib.
Each row crosses the JVM <-> Python boundary, the usual cost of plain @udf."""
import hashlib, json, re, urllib.parse
from pyspark.sql import functions as F, types as T
from common import SCALE, spark, emit

s = spark("python_udf")
n = int(2_000_000 * SCALE)
logs = s.range(n).select(F.concat(
    F.lit("GET /item?id="), F.col("id"), F.lit("&ref="), (F.col("id") % 97).cast("string"),
    F.lit(" ua="), F.element_at(F.array(F.lit("Mozilla/5.0"), F.lit("curl/8.5"), F.lit("python-requests/2.32")),
                                (F.col("id") % 3 + 1).cast("int")),
    F.lit(" payload="), F.to_json(F.struct((F.col("id") % 1000).alias("k"), (F.col("id") * 7 % 13).alias("v")))).alias("line"))

PAT = re.compile(r"GET (\S+) ua=(\S+) payload=(\{.*\})")


@F.udf(T.StructType([T.StructField("ref", T.IntegerType()), T.StructField("agent", T.StringType()),
                     T.StructField("v", T.IntegerType()), T.StructField("h", T.StringType())]))
def parse(line):
    m = PAT.match(line)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(m.group(1)).query)
    p = json.loads(m.group(3))
    return (int(q["ref"][0]), m.group(2).split("/")[0], p["v"], hashlib.sha1(line.encode()).hexdigest()[:2])


r = logs.select(parse("line").alias("p")).select("p.*")
emit(r.groupBy("agent", "h").agg(F.count("*").alias("n"), F.sum("ref").alias("ref"), F.sum("v").alias("v"))
     .orderBy("agent", "h").collect())

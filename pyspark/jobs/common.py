"""Shared helpers for the test jobs: one SparkSession and one canonical RESULT line per job.

Each job prints exactly one line `RESULT <json>` to stdout. run.sh hashes it twice:
- exact : md5 of the line as printed (floats with full repr)
- round : md5 after rounding every float to 9 significant digits
Two architectures agree if `round` matches; `exact` shows where the last bits differ."""
import json, os, sys
from pyspark.sql import SparkSession

SCALE = float(os.environ.get("SCALE", "1"))  # 1 = about 10 million fact rows


def spark(name):
    return (SparkSession.builder.appName(name)
            .config("spark.sql.shuffle.partitions", os.environ.get("SHUFFLE_PARTITIONS", "32"))
            .config("spark.sql.execution.arrow.pyspark.enabled", "true")
            .getOrCreate())


def _plain(v):
    if hasattr(v, "asDict"):
        return {k: _plain(x) for k, x in v.asDict().items()}
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if hasattr(v, "toArray"):  # pyspark.ml vectors
        return [float(x) for x in v.toArray()]
    if hasattr(v, "item"):  # numpy scalars
        return v.item()
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def emit(result):
    print("RESULT " + json.dumps(_plain(result), sort_keys=True), flush=True)
    s = SparkSession.getActiveSession()
    if s is not None:
        s.stop()  # stop explicitly: a JVM left to shut down on its own can hang under emulation

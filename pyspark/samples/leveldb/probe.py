"""Open a LevelDB or RocksDB store through the jars shipped with Spark: the same JNI libraries the standalone
shuffle service loads for spark.shuffle.service.db.backend=LEVELDB / ROCKSDB.
Usage: spark-submit probe.py LEVELDB|ROCKSDB   (run each in its own JVM: a failed native load can kill the JVM)"""
import sys, tempfile
from pyspark.sql import SparkSession

name = sys.argv[1]
jvm = SparkSession.builder.appName("db-probe").config("spark.ui.enabled", "false").getOrCreate()._jvm
d = tempfile.mkdtemp()
try:
    if name == "LEVELDB":
        db = jvm.org.fusesource.leveldbjni.JniDBFactory.factory.open(jvm.java.io.File(d), jvm.org.iq80.leveldb.Options().createIfMissing(True))
    else:
        db = jvm.org.rocksdb.RocksDB.open(jvm.org.rocksdb.Options().setCreateIfMissing(True), d)
    db.close()
    print(f"PROBE {name} ok")
except Exception as e:
    print(f"PROBE {name} FAILED")

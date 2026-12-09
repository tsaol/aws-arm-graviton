# Test image: official Spark image (multi-arch) + the Python libraries the test jobs use.
# Build per architecture: docker build --platform linux/arm64 -t pyspark-test:arm64 .
ARG SPARK_IMAGE=apache/spark:3.5.10-python3
FROM ${SPARK_IMAGE}
USER root
COPY requirements-jobs.txt /tmp/requirements-jobs.txt
RUN pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements-jobs.txt
USER spark

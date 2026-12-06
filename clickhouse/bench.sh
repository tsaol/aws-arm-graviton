#!/bin/bash
# ClickHouse ClickBench benchmark, same steps on any arch. Runs as root in $WORK.
# Env: TAG ROUNDS RUNS DUR CONC_LIST PARTS WORK SKIP_PKG SKIP_COLD DROP_DATA
#   CONC_LIST default: "N/2 N 2N" with N = nproc. PARTS: number of hits_*.parquet files to load (default 100 = full set).
# Needs summary.py next to it in $WORK; downloads ClickBench create.sql and queries.sql (pinned commit, sha256-checked).
# Writes progress.log and, when finished, res/summary.json. Finished steps are skipped on rerun (after a reboot).
set -uo pipefail
TAG=${TAG:-26.8.56.12}; ROUNDS=${ROUNDS:-3}; RUNS=${RUNS:-5}; DUR=${DUR:-120}; PARTS=${PARTS:-100}
N=$(nproc); CONC_LIST=${CONC_LIST:-$((N / 2)) $N $((N * 2))}
WORK=${WORK:-/root/chbench}
mkdir -p $WORK/res $WORK/data $WORK/ch; cd $WORK
P=$WORK/progress.log
log(){ echo "$(date -u +%FT%TZ) $*" | tee -a $P; }
# one query over HTTP; body = SQL on stdin; prints result; exit != 0 on error
Q(){ curl -sS --fail-with-body -m 3600 'http://127.0.0.1:8123/' --data-binary @- "$@"; }
log "start arch=$(uname -m) nproc=$N tag=$TAG"

# 1. packages
if [ -z "${SKIP_PKG:-}" ]; then
  dnf install -y docker python3 >/dev/null 2>&1 || log "dnf failed"
  systemctl enable --now docker
fi

# 2. ClickHouse server (official multi-arch image, default config); data on the host EBS volume
up(){ for _ in $(seq 1 120); do echo 'SELECT 1' | Q >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
if ! docker inspect ch >/dev/null 2>&1; then
  docker run -d --name ch --network host --ulimit nofile=262144:262144 \
    -e CLICKHOUSE_SKIP_USER_SETUP=1 \
    -v $WORK/ch:/var/lib/clickhouse -v $WORK/data:/var/lib/clickhouse/user_files \
    clickhouse/clickhouse-server:$TAG >/dev/null || { log "docker run failed"; exit 1; }
else docker start ch >/dev/null; fi
up || { log "server not up"; docker logs ch 2>&1 | tail -50 >> $P; exit 1; }
log "clickhouse up: $(echo 'SELECT version()' | Q)"

# 3. data: ClickBench hits, 100 parquet files (about 14 GB), not timed
cd $WORK/data
if [ -f .dl_ok ]; then log "download skipped (already done)"; else
  t0=$(date +%s)
  seq 0 $((PARTS - 1)) | xargs -P 32 -I{} curl -sS --retry 10 --retry-all-errors -C - -o hits_{}.parquet \
    https://datasets.clickhouse.com/hits_compatible/athena_partitioned/hits_{}.parquet
  [ $(ls hits_*.parquet | wc -l) -eq $PARTS ] || { log "download incomplete"; exit 1; }
  touch .dl_ok; log "download done $(( $(date +%s) - t0 ))s, $(du -sh . | cut -f1)"
fi
chmod 644 hits_*.parquet; cd $WORK

# 3b. ClickBench table definition and queries, from a pinned commit (CC BY-NC-SA 4.0, not copied into this repo)
CB=https://raw.githubusercontent.com/ClickHouse/ClickBench/3f6d4ecff1d28e0dc4739e264f5333d548c59c27/clickhouse
for f in create.sql:40c3d968ef778a6afaeea0312b2f298e35628c03500601f9ab9bcf8f50c1a96e queries.sql:a7d6673357348ee9680443216b6f26f30d1dce9f313b419d38502417b2c2a219; do
  n=${f%%:*}; h=${f#*:}
  [ -f $WORK/$n ] || curl -sSf --retry 5 -o $WORK/$n $CB/$n || { log "download $n failed"; exit 1; }
  echo "$h  $WORK/$n" | sha256sum -c --quiet - || { log "checksum of $n failed"; exit 1; }
done

# 4. schema + load (timed), then wait for background merges to finish so all machines are measured in the same state
if [ -f $WORK/res/load.json ]; then log "load skipped (already done)"; else
  Q < $WORK/create.sql || { log "DDL failed"; exit 1; }
  echo 'TRUNCATE TABLE hits' | Q
  t0=$(date +%s.%N)
  echo "INSERT INTO hits SELECT * FROM file('hits_*.parquet') SETTINGS max_insert_threads = $((N / 4))" | Q || { log "load failed"; exit 1; }
  t1=$(date +%s.%N)
  for _ in $(seq 1 3600); do [ "$(echo 'SELECT count() FROM system.merges' | Q)" = 0 ] && break; sleep 1; done
  t2=$(date +%s.%N)
  ROWS=$(echo 'SELECT count() FROM hits' | Q); BYTES=$(echo "SELECT total_bytes FROM system.tables WHERE database = 'default' AND name = 'hits'" | Q)
  PARTS_N=$(echo "SELECT count() FROM system.parts WHERE table = 'hits' AND active" | Q); SRC=$(cat $WORK/data/hits_*.parquet | wc -c)
  python3 -c "print('{\"load_s\":%.1f,\"merge_wait_s\":%.1f,\"rows\":$ROWS,\"table_bytes\":$BYTES,\"active_parts\":$PARTS_N,\"parquet_GB\":%.2f,\"MBps\":%.1f}'%($t1-$t0,$t2-$t1,$SRC/1e9,$SRC/1e6/($t1-$t0)))" > $WORK/res/load.json
  log "load done $(cat $WORK/res/load.json)"
fi
[ -n "${DROP_DATA:-}" ] && rm -f $WORK/data/hits_*.parquet $WORK/data/.dl_ok

# 5. queries: one file per line of queries.sql, named q01..q43
mkdir -p $WORK/q; i=0
while IFS= read -r line; do [ -n "$line" ] || continue; i=$((i + 1)); printf '%s\n' "$line" > $WORK/q/q$(printf %02d $i).sql; done < $WORK/queries.sql
QS=$(cd $WORK/q && ls q*.sql | sort)
cd $WORK/q
ms(){ # run query file $1 once, print elapsed ms (curl wall time), or -1 if the query failed; output to $2
  local t; t=$(curl -sS --fail -m 3600 -o "${2:-/dev/null}" -w '%{time_total}' 'http://127.0.0.1:8123/' --data-binary @$1) || { echo -1; return 1; }
  python3 -c "import sys; print(round(float(sys.argv[1]) * 1000))" "$t"; }

# 6. ROUNDS rounds; each round = single-query suite (1 warm-up + RUNS timed runs per query)
#    + concurrency sweep (CONC_LIST clients, DUR seconds each, all 43 queries round-robin)
conc_run(){ # clients dur outprefix
  local n=$1 d=$2 o=$3; rm -f ${o}_*.txt; local end=$(( $(date +%s) + d ))
  for c in $(seq 1 $n); do
    ( arr=($QS); i=$c
      while [ $(date +%s) -lt $end ]; do q=${arr[$(( i % ${#arr[@]} ))]}; i=$((i + 1))
        a=$(date +%s%N); curl -sS --fail -m 3600 -o /dev/null 'http://127.0.0.1:8123/' --data-binary @$q 2>/dev/null && ok=1 || ok=0; b=$(date +%s%N)
        echo "${q%.sql} $(( (b - a) / 1000000 )) $ok" >> ${o}_$c.txt; done ) &
  done; wait; }
for R in $(seq 1 $ROUNDS); do
  [ -f $WORK/res/round$R.done ] && { log "round $R already done"; continue; }
  : > $WORK/res/single_r$R.csv
  for q in $QS; do
    ms $q $WORK/res/${q%.sql}.out >/dev/null || log "query $q failed"
    ts=""; for r in $(seq 1 $RUNS); do ts="$ts $(ms $q)"; done
    echo "${q%.sql},$(md5sum < $WORK/res/${q%.sql}.out | cut -c1-12),$ts" >> $WORK/res/single_r$R.csv
  done
  for n in $CONC_LIST; do conc_run $n $DUR $WORK/res/conc_r${R}_c$n; done
  touch $WORK/res/round$R.done; log "round $R done"
done

# 7. cold pass: before each query restart ClickHouse (empties its caches) and drop the OS page cache; run once
if [ ! -f $WORK/res/cold.csv ] && [ -z "${SKIP_COLD:-}" ]; then
  : > $WORK/res/cold.tmp
  for q in $QS; do
    docker restart ch >/dev/null; sync; echo 3 > /proc/sys/vm/drop_caches
    up || { log "WARN cold $q: server not up after restart, skipped"; continue; }
    echo "${q%.sql},$(ms $q)" >> $WORK/res/cold.tmp
  done
  mv $WORK/res/cold.tmp $WORK/res/cold.csv; log "cold done"
fi

# 8. summary
TOKEN=$(curl -s -m 2 -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')
export ITYPE=$(curl -s -m 2 -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/instance-type)
export WORK ROUNDS DUR CONC_LIST
python3 $WORK/summary.py > $WORK/res/summary.json.tmp && mv $WORK/res/summary.json.tmp $WORK/res/summary.json
log "ALL DONE"

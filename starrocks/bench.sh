#!/bin/bash
# StarRocks SSB benchmark, same steps on any arch.
# Env: SF CHUNKS CONC_LIST DUR RUNS ROUNDS WORK TAG LOADP SKIP_PKG SKIP_COLD
# Needs summary.py next to it in $WORK.
#      DROP_DATA=1 deletes the generated .tbl files at the end (default: keep them, about 60 GB at SF100,
#      so a rerun after a reboot can load again without regenerating). KEEP_DATA is no longer used.
set -uo pipefail
SF=${SF:-100}; CHUNKS=${CHUNKS:-16}; CONC_LIST=${CONC_LIST:-8 16 32}; DUR=${DUR:-120}; RUNS=${RUNS:-5}; ROUNDS=${ROUNDS:-3}
WORK=${WORK:-/root/srbench}; TAG=${TAG:-4.1.8}; LOADP=${LOADP:-8}
mkdir -p $WORK/res $WORK/data; cd $WORK
P=$WORK/progress.log
log(){ echo "$(date -u +%FT%TZ) $*" | tee -a $P; }
M(){ mysql -h127.0.0.1 -P9030 -uroot "$@"; }
log "start SF=$SF arch=$(uname -m)"

# 1. packages
if [ -z "${SKIP_PKG:-}" ]; then
  dnf install -y docker git gcc make mariadb105 python3 >/dev/null 2>&1 || log "dnf failed"
  systemctl enable --now docker
fi
command -v mysql >/dev/null || { log "no mysql client"; exit 1; }

# 2. StarRocks all-in-one
docker rm -f sr >/dev/null 2>&1
docker run -d --name sr --network host starrocks/allin1-ubuntu:$TAG >/dev/null || { log "docker run failed"; exit 1; }
for i in $(seq 1 120); do M -e "show backends\G" 2>/dev/null | grep -q "Alive: true" && break; sleep 5; done
M -e "show backends\G" | grep -q "Alive: true" || { log "BE not alive"; docker logs sr | tail -50 >> $P; exit 1; }
log "starrocks up: $(M -N -e 'select current_version()')"

# 3. data
if [ ! -x $WORK/ssb-dbgen/dbgen ]; then
  git clone -q https://github.com/electrum/ssb-dbgen.git $WORK/ssb-dbgen && (cd $WORK/ssb-dbgen && make CC="gcc -fcommon" >/dev/null 2>&1)
fi
[ -x $WORK/ssb-dbgen/dbgen ] || { log "dbgen build failed"; exit 1; }
cd $WORK/data
if [ -f .gen_ok ]; then log "datagen skipped (already done)"; else
cp $WORK/ssb-dbgen/dists.dss .
t0=$(date +%s)
for T in c p s d; do $WORK/ssb-dbgen/dbgen -f -s $SF -T $T >/dev/null 2>&1 & done
for i in $(seq 1 $CHUNKS); do $WORK/ssb-dbgen/dbgen -f -s $SF -T l -C $CHUNKS -S $i >/dev/null 2>&1 & done
wait
ls lineorder.tbl* >/dev/null 2>&1 || { log "no lineorder files"; exit 1; }
touch .gen_ok; log "datagen done $(( $(date +%s)-t0 ))s, $(du -sh . | cut -f1)"
fi
# strip trailing '|' (idempotent; not timed as part of load)
ls *.tbl* | xargs -P $(nproc) -I{} sed -i 's/|$//' {}
log "strip done"

# 4. schema
B=$(( $(nproc)*3 ))
M <<SQL
SET GLOBAL enable_query_cache=false;
DROP DATABASE IF EXISTS ssb; CREATE DATABASE ssb; USE ssb;
CREATE TABLE customer (c_custkey INT NOT NULL, c_name VARCHAR(26), c_address VARCHAR(41), c_city VARCHAR(11), c_nation VARCHAR(16), c_region VARCHAR(13), c_phone VARCHAR(16), c_mktsegment VARCHAR(11)) DUPLICATE KEY(c_custkey) DISTRIBUTED BY HASH(c_custkey) BUCKETS 12 PROPERTIES("replication_num"="1");
CREATE TABLE dates (d_datekey INT NOT NULL, d_date VARCHAR(20), d_dayofweek VARCHAR(10), d_month VARCHAR(11), d_year INT, d_yearmonthnum INT, d_yearmonth VARCHAR(9), d_daynuminweek INT, d_daynuminmonth INT, d_daynuminyear INT, d_monthnuminyear INT, d_weeknuminyear INT, d_sellingseason VARCHAR(14), d_lastdayinweekfl INT, d_lastdayinmonthfl INT, d_holidayfl INT, d_weekdayfl INT) DUPLICATE KEY(d_datekey) DISTRIBUTED BY HASH(d_datekey) BUCKETS 1 PROPERTIES("replication_num"="1");
CREATE TABLE supplier (s_suppkey INT NOT NULL, s_name VARCHAR(26), s_address VARCHAR(26), s_city VARCHAR(11), s_nation VARCHAR(16), s_region VARCHAR(13), s_phone VARCHAR(16)) DUPLICATE KEY(s_suppkey) DISTRIBUTED BY HASH(s_suppkey) BUCKETS 12 PROPERTIES("replication_num"="1");
CREATE TABLE part (p_partkey INT NOT NULL, p_name VARCHAR(23), p_mfgr VARCHAR(7), p_category VARCHAR(8), p_brand VARCHAR(10), p_color VARCHAR(12), p_type VARCHAR(26), p_size INT, p_container VARCHAR(11)) DUPLICATE KEY(p_partkey) DISTRIBUTED BY HASH(p_partkey) BUCKETS 12 PROPERTIES("replication_num"="1");
CREATE TABLE lineorder (lo_orderkey INT NOT NULL, lo_linenumber INT, lo_custkey INT, lo_partkey INT, lo_suppkey INT, lo_orderdate INT, lo_orderpriority VARCHAR(16), lo_shippriority INT, lo_quantity INT, lo_extendedprice INT, lo_ordtotalprice INT, lo_discount INT, lo_revenue INT, lo_supplycost INT, lo_tax INT, lo_commitdate INT, lo_shipmode VARCHAR(11)) DUPLICATE KEY(lo_orderkey) DISTRIBUTED BY HASH(lo_orderkey) BUCKETS $B PROPERTIES("replication_num"="1");
SQL
[ $? -eq 0 ] || { log "DDL failed"; exit 1; }

# 5. load (timed)
sl(){ # table file
  curl -s --location-trusted -u root: -H "label:$(basename $2 | tr . _)_$RANDOM$RANDOM" -H "column_separator:|" -H "timeout:7200" -H "Expect:100-continue" -T $2 http://127.0.0.1:8030/api/ssb/$1/_stream_load > $WORK/res/load_$(basename $2).json
  grep -q '"Status": *"Success"' $WORK/res/load_$(basename $2).json || echo "LOADFAIL $2" | tee -a $P >> $WORK/res/loadfail.txt
}
export -f sl; export WORK P
rm -f $WORK/res/loadfail.txt
t0=$(date +%s.%N)
sl customer customer.tbl & sl part part.tbl & sl supplier supplier.tbl & sl dates date.tbl & wait
t1=$(date +%s.%N)
ls lineorder.tbl* | xargs -P $LOADP -I{} bash -c 'sl lineorder {}'
t2=$(date +%s.%N)
LO_BYTES=$(cat lineorder.tbl* | wc -c)
ROWS=$(M -N -e "select count(*) from ssb.lineorder")
python3 -c "print('{\"dims_s\":%.1f,\"lineorder_s\":%.1f,\"lineorder_rows\":$ROWS,\"lineorder_GB\":%.2f,\"MBps\":%.1f}'%($t1-$t0,$t2-$t1,$LO_BYTES/1e9,$LO_BYTES/1e6/($t2-$t1)))" > $WORK/res/load.json
log "load done $(cat $WORK/res/load.json)"
[ -s $WORK/res/loadfail.txt ] && { log "load had failures"; exit 1; }
M -e "use ssb; ANALYZE FULL TABLE lineorder WITH SYNC MODE; ANALYZE FULL TABLE customer WITH SYNC MODE; ANALYZE FULL TABLE part WITH SYNC MODE; ANALYZE FULL TABLE supplier WITH SYNC MODE; ANALYZE FULL TABLE dates WITH SYNC MODE;" >/dev/null
log "analyze done"
# keep the generated files: after a reboot the container starts fresh and the load must run again
[ -n "${DROP_DATA:-}" ] && rm -f $WORK/data/*.tbl* $WORK/data/.gen_ok

# 6. queries
mkdir -p $WORK/q; cd $WORK/q
J="lineorder, dates, part, supplier where lo_orderdate = d_datekey and lo_partkey = p_partkey and lo_suppkey = s_suppkey"
cat > q1.1.sql <<Q
select sum(lo_extendedprice*lo_discount) as revenue from lineorder, dates where lo_orderdate = d_datekey and d_year = 1993 and lo_discount between 1 and 3 and lo_quantity < 25;
Q
cat > q1.2.sql <<Q
select sum(lo_extendedprice*lo_discount) as revenue from lineorder, dates where lo_orderdate = d_datekey and d_yearmonthnum = 199401 and lo_discount between 4 and 6 and lo_quantity between 26 and 35;
Q
cat > q1.3.sql <<Q
select sum(lo_extendedprice*lo_discount) as revenue from lineorder, dates where lo_orderdate = d_datekey and d_weeknuminyear = 6 and d_year = 1994 and lo_discount between 5 and 7 and lo_quantity between 26 and 35;
Q
cat > q2.1.sql <<Q
select sum(lo_revenue), d_year, p_brand from $J and p_category = 'MFGR#12' and s_region = 'AMERICA' group by d_year, p_brand order by d_year, p_brand;
Q
cat > q2.2.sql <<Q
select sum(lo_revenue), d_year, p_brand from $J and p_brand between 'MFGR#2221' and 'MFGR#2228' and s_region = 'ASIA' group by d_year, p_brand order by d_year, p_brand;
Q
cat > q2.3.sql <<Q
select sum(lo_revenue), d_year, p_brand from $J and p_brand = 'MFGR#2239' and s_region = 'EUROPE' group by d_year, p_brand order by d_year, p_brand;
Q
J3="customer, lineorder, supplier, dates where lo_custkey = c_custkey and lo_suppkey = s_suppkey and lo_orderdate = d_datekey"
cat > q3.1.sql <<Q
select c_nation, s_nation, d_year, sum(lo_revenue) as revenue from $J3 and c_region = 'ASIA' and s_region = 'ASIA' and d_year >= 1992 and d_year <= 1997 group by c_nation, s_nation, d_year order by d_year asc, revenue desc;
Q
cat > q3.2.sql <<Q
select c_city, s_city, d_year, sum(lo_revenue) as revenue from $J3 and c_nation = 'UNITED STATES' and s_nation = 'UNITED STATES' and d_year >= 1992 and d_year <= 1997 group by c_city, s_city, d_year order by d_year asc, revenue desc;
Q
cat > q3.3.sql <<Q
select c_city, s_city, d_year, sum(lo_revenue) as revenue from $J3 and (c_city='UNITED KI1' or c_city='UNITED KI5') and (s_city='UNITED KI1' or s_city='UNITED KI5') and d_year >= 1992 and d_year <= 1997 group by c_city, s_city, d_year order by d_year asc, revenue desc;
Q
cat > q3.4.sql <<Q
select c_city, s_city, d_year, sum(lo_revenue) as revenue from $J3 and (c_city='UNITED KI1' or c_city='UNITED KI5') and (s_city='UNITED KI1' or s_city='UNITED KI5') and d_yearmonth = 'Dec1997' group by c_city, s_city, d_year order by d_year asc, revenue desc;
Q
J4="dates, customer, supplier, part, lineorder where lo_custkey = c_custkey and lo_suppkey = s_suppkey and lo_partkey = p_partkey and lo_orderdate = d_datekey"
cat > q4.1.sql <<Q
select d_year, c_nation, sum(lo_revenue - lo_supplycost) as profit from $J4 and c_region = 'AMERICA' and s_region = 'AMERICA' and (p_mfgr = 'MFGR#1' or p_mfgr = 'MFGR#2') group by d_year, c_nation order by d_year, c_nation;
Q
cat > q4.2.sql <<Q
select d_year, s_nation, p_category, sum(lo_revenue - lo_supplycost) as profit from $J4 and c_region = 'AMERICA' and s_region = 'AMERICA' and (d_year = 1997 or d_year = 1998) and (p_mfgr = 'MFGR#1' or p_mfgr = 'MFGR#2') group by d_year, s_nation, p_category order by d_year, s_nation, p_category;
Q
cat > q4.3.sql <<Q
select d_year, s_city, p_brand, sum(lo_revenue - lo_supplycost) as profit from $J4 and s_nation = 'UNITED STATES' and (d_year = 1997 or d_year = 1998) and p_category = 'MFGR#14' group by d_year, s_city, p_brand order by d_year, s_city, p_brand;
Q
QS=$(ls q*.sql | sort -V)

# 6. ROUNDS rounds; each round = single-query suite (1 warm-up + RUNS timed runs per query)
#    + concurrency sweep (CONC_LIST clients, DUR seconds each, all 13 queries round-robin)
conc_run(){ # clients dur outprefix
  local n=$1 d=$2 o=$3; rm -f ${o}_*.txt; local end=$(( $(date +%s)+d ))
  for c in $(seq 1 $n); do
    ( arr=($QS); i=$c
      while [ $(date +%s) -lt $end ]; do q=${arr[$(( i % ${#arr[@]} ))]}; i=$((i+1))
        a=$(date +%s%N); M -N ssb < $q > /dev/null 2>&1 && ok=1 || ok=0; b=$(date +%s%N)
        echo "${q%.sql} $(( (b-a)/1000000 )) $ok" >> ${o}_$c.txt; done ) &
  done; wait; }
for R in $(seq 1 $ROUNDS); do
  [ -f $WORK/res/round$R.done ] && { log "round $R already done"; continue; }
  : > $WORK/res/single_r$R.csv
  for q in $QS; do
    M -N ssb < $q > $WORK/res/${q%.sql}.out || log "query $q failed"
    ts=""
    for r in $(seq 1 $RUNS); do
      a=$(date +%s%N); M -N ssb < $q > /dev/null; b=$(date +%s%N); ts="$ts $(( (b-a)/1000000 ))"
    done
    echo "${q%.sql},$(md5sum < $WORK/res/${q%.sql}.out | cut -c1-12),$ts" >> $WORK/res/single_r$R.csv
  done
  for n in $CONC_LIST; do conc_run $n $DUR $WORK/res/conc_r${R}_c$n; done
  touch $WORK/res/round$R.done; log "round $R done"
done

# 7. cold pass: before each query restart StarRocks (empties BE page cache) and drop the OS page cache; run once
if [ ! -f $WORK/res/cold.csv ] && [ -z "${SKIP_COLD:-}" ]; then
  : > $WORK/res/cold.tmp
  for q in $QS; do
    docker restart sr >/dev/null; sync; echo 3 > /proc/sys/vm/drop_caches
    for i in $(seq 1 120); do M -N -e "select 1" >/dev/null 2>&1 && M -e "show backends\G" 2>/dev/null | grep -q "Alive: true" && break; sleep 2; done
    M -e "show backends\G" 2>/dev/null | grep -q "Alive: true" || { log "WARN cold $q: BE not alive after restart, skipped"; continue; }
    sleep 5
    a=$(date +%s%N); M -N ssb < $q > /dev/null || log "WARN cold $q failed"; b=$(date +%s%N)
    echo "${q%.sql},$(( (b-a)/1000000 ))" >> $WORK/res/cold.tmp
  done
  mv $WORK/res/cold.tmp $WORK/res/cold.csv; log "cold done"
fi

# 8. summary (per round and overall)
TOKEN=$(curl -s -m 2 -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')
md(){ curl -s -m 2 -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/$1; }
export ITYPE=$(md instance-type)
export WORK SF ROUNDS DUR CONC_LIST
python3 $WORK/summary.py > $WORK/res/summary.json
log "ALL DONE"

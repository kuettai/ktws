#!/usr/bin/env bash
# Bench 4 setup: two Athena workgroups (engine v3, DuckDB) and TPC-H SF10 + SF100 as Parquet in
# Glue databases rrb_tpch_sf10 / rrb_tpch_sf100. Source: public TPC-H text files from
# s3://redshift-downloads/TPC-H/2.18/ (us-east-1). The CTAS conversion runs on engine v3.
. "$(dirname "$0")/../common.sh"
B=4
ensure_stage_bucket
RES="s3://$STAGE_BUCKET/athena-results/b4/"
DATA="s3://$STAGE_BUCKET/b4-tpch"

for wg in rrb-b4-prep rrb-b4-v3 rrb-b4-duckdb; do
  if ! aws athena get-work-group --region us-east-1 --work-group "$wg" >/dev/null 2>&1; then
    eng="Athena engine version 3"; [ "$wg" = rrb-b4-duckdb ] && eng=DuckDB; enf=true; [ "$wg" = rrb-b4-prep ] && enf=false
    aws athena create-work-group --region us-east-1 --name "$wg" \
      --configuration "{\"ResultConfiguration\":{\"OutputLocation\":\"$RES$wg/\"},\"EnforceWorkGroupConfiguration\":$enf,\"PublishCloudWatchMetricsEnabled\":true,\"EngineVersion\":{\"SelectedEngineVersion\":\"$eng\"}}" \
      --tags Key=Project,Value=$PROJECT Key=Bench,Value=$B
  fi
done
aws athena get-work-group --region us-east-1 --work-group rrb-b4-duckdb --query 'WorkGroup.Configuration.EngineVersion' --output text

q() { r=$(athena_run rrb-b4-prep "$1"); echo "$r" | cut -f1-4 >&2; case "$r" in SUCCEEDED*) ;; *) echo "FAILED: $1 :: $r" >&2; return 1;; esac; }

for db in rrb_tpch_raw rrb_tpch_sf10 rrb_tpch_sf100; do
  q "CREATE DATABASE IF NOT EXISTS $db"
done

# TPC-H column lists: name:type
declare -A COLS=(
 [region]="r_regionkey:bigint r_name:varchar(25) r_comment:varchar(152)"
 [nation]="n_nationkey:bigint n_name:varchar(25) n_regionkey:bigint n_comment:varchar(152)"
 [supplier]="s_suppkey:bigint s_name:varchar(25) s_address:varchar(40) s_nationkey:bigint s_phone:varchar(15) s_acctbal:decimal(15,2) s_comment:varchar(101)"
 [customer]="c_custkey:bigint c_name:varchar(25) c_address:varchar(40) c_nationkey:bigint c_phone:varchar(15) c_acctbal:decimal(15,2) c_mktsegment:varchar(10) c_comment:varchar(117)"
 [part]="p_partkey:bigint p_name:varchar(55) p_mfgr:varchar(25) p_brand:varchar(10) p_type:varchar(25) p_size:integer p_container:varchar(10) p_retailprice:decimal(15,2) p_comment:varchar(23)"
 [partsupp]="ps_partkey:bigint ps_suppkey:bigint ps_availqty:integer ps_supplycost:decimal(15,2) ps_comment:varchar(199)"
 [orders]="o_orderkey:bigint o_custkey:bigint o_orderstatus:varchar(1) o_totalprice:decimal(15,2) o_orderdate:date o_orderpriority:varchar(15) o_clerk:varchar(15) o_shippriority:integer o_comment:varchar(79)"
 [lineitem]="l_orderkey:bigint l_partkey:bigint l_suppkey:bigint l_linenumber:integer l_quantity:decimal(15,2) l_extendedprice:decimal(15,2) l_discount:decimal(15,2) l_tax:decimal(15,2) l_returnflag:varchar(1) l_linestatus:varchar(1) l_shipdate:date l_commitdate:date l_receiptdate:date l_shipinstruct:varchar(25) l_shipmode:varchar(10) l_comment:varchar(44)"
)
TABLES="region nation supplier customer part partsupp orders lineitem"

# SF100 raw: one folder per table. SF10 raw: all tables are files in one folder, so one generic
# 16-string-column table and a "$path" filter per table.
for t in $TABLES; do
  ddl=""; for c in ${COLS[$t]}; do ddl="$ddl${ddl:+, }${c%%:*} string"; done
  q "CREATE EXTERNAL TABLE IF NOT EXISTS rrb_tpch_raw.${t}_sf100 ($ddl) ROW FORMAT DELIMITED FIELDS TERMINATED BY '|' STORED AS TEXTFILE LOCATION 's3://redshift-downloads/TPC-H/2.18/100GB/$t/'"
done
g=""; for i in $(seq 1 16); do g="$g${g:+, }c$i string"; done
q "CREATE EXTERNAL TABLE IF NOT EXISTS rrb_tpch_raw.all_sf10 ($g) ROW FORMAT DELIMITED FIELDS TERMINATED BY '|' STORED AS TEXTFILE LOCATION 's3://redshift-downloads/TPC-H/2.18/10GB/'"

ctas() {  # ctas <sf> <table>
  local sf=$1 t=$2 sel="" i=1 src where=""
  for c in ${COLS[$t]}; do
    n=${c%%:*}; ty=${c#*:}
    if [ "$sf" = 10 ]; then col="c$i"; else col="$n"; fi
    sel="$sel${sel:+, }CAST($col AS $ty) AS $n"; i=$((i+1))
  done
  if [ "$sf" = 10 ]; then src="rrb_tpch_raw.all_sf10"; where="WHERE \"\$path\" LIKE '%/$t.tbl'"; else src="rrb_tpch_raw.${t}_sf100"; fi
  if aws glue get-table --region us-east-1 --database-name rrb_tpch_sf$sf --name "$t" >/dev/null 2>&1; then log "sf$sf.$t exists"; return; fi
  log "CTAS sf$sf.$t"
  q "CREATE TABLE rrb_tpch_sf$sf.$t WITH (format='PARQUET', write_compression='ZSTD', external_location='$DATA/sf$sf/$t/') AS SELECT $sel FROM $src $where"
}
for sf in 10 100; do for t in $TABLES; do ctas $sf $t; done; done
for sf in 10 100; do
  for t in $TABLES; do
    aws glue tag-resource --region us-east-1 --resource-arn "arn:aws:glue:us-east-1:$ACCOUNT:table/rrb_tpch_sf$sf/$t" --tags-to-add Project=$PROJECT,Bench=$B 2>/dev/null || true
  done
done
log "bench4 setup done"

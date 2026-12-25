#!/usr/bin/env bash
# Usage: bash download_trips.sh 2025-01
set -euo pipefail
month=$1
next_month=$(date -d "$month-01 +1 month" +%F)
columns=trip_id,taxi_id,trip_start_timestamp,trip_end_timestamp,trip_seconds,trip_miles,pickup_community_area,dropoff_community_area,fare,tips,tolls,extras,trip_total,payment_type,company
mkdir -p data

download() {
  curl -fsS --compressed --retry 3 -o "data/$month-$1.csv" -G https://data.cityofchicago.org/resource/ajtu-isnz.csv \
    --data-urlencode "\$select=$columns" \
    --data-urlencode "\$where=trip_start_timestamp >= '$2' AND trip_start_timestamp < '$3'" \
    --data-urlencode "\$limit=1000000"
}

download a "$month-01" "$month-09" & a=$!
download b "$month-09" "$month-17" & b=$!
download c "$month-17" "$month-25" & c=$!
download d "$month-25" "$next_month" & d=$!
for p in $a $b $c $d; do wait "$p"; done
echo "Done: $(cat data/$month-?.csv | grep -vc '^"trip_id"') trips"

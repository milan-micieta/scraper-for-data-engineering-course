#!/usr/bin/env bash
# Replay raw zóny data lake-u do stagingu a martu predajov iných tímov (kapitola 6.9).
#   1. skopíruje datasety datalake/raw/<zdroj>/<dataset>/ do kontajnera Postgresu (/tmp/lake/...),
#   2. spustí staging loadery (zapíšu staging.load_log) a ETL martu dwh/external.
# Predpoklad: scripts/datalake.py ingest už bežal (raw je aktuálny) a mart letenky (dwh/flights) existuje.
# Použitie (Git Bash / Linux):  bash dwh/replay_from_lake.sh [--lascala]
#   --lascala  načíta aj La Scala (dwh/lascala/03 -> 01 -> 02 -> 10, ~10 min, 686 MB)
set -euo pipefail
export MSYS_NO_PATHCONV=1                      # Git Bash: neprekladať /tmp/... na cesty Windows
C=${PG_CONTAINER:-t10-dwh-pg}
ROOT=$(cd "$(dirname "$0")/.." && (pwd -W 2>/dev/null || pwd))
PSQL=(docker exec -i "$C" psql -v ON_ERROR_STOP=1 -U postgres -d ticketlake -q)

to_container() {                               # dataset = <zdroj>/<dataset>
  local ds=$1 src=${1%%/*}
  docker exec "$C" sh -c "rm -rf /tmp/lake/$ds && mkdir -p /tmp/lake/$src"
  docker cp -q "$ROOT/datalake/raw/$ds" "$C:/tmp/lake/$src/"
  echo "raw/$ds -> $C:/tmp/lake/$ds"
}

run() { echo "== $1"; "${PSQL[@]}" -f - < "$ROOT/$1"; }

for ds in skupina6/flight_sales skupina6/theatre_events skupina1/flight_sales skupina1/theatre_sales \
          skupina2/flight_sales skupina2/theatre_sales; do
  to_container "$ds"
done
run dwh/team6/01_load_staging.sql
run dwh/team1/01_load_staging.sql
run dwh/team2/01_load_staging.sql

if [[ ${1:-} == --lascala ]]; then
  to_container lascala/snapshots
  run dwh/lascala/03_load_staging.sql
  run dwh/lascala/01_ddl.sql
  run dwh/lascala/02_etl.sql
  run dwh/lascala/10_analyza.sql
fi

run dwh/external/01_ddl.sql
run dwh/external/02_etl.sql
run dwh/external/10_analyza.sql
docker exec "$C" rm -rf /tmp/lake

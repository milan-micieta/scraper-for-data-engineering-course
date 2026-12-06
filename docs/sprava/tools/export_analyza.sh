#!/usr/bin/env bash
# Export výsledkov analytických pohľadov (dwh/flights, dwh/lascala, dwh/external: 10_analyza.sql) do CSV pre grafy a správu.
# Použitie: CONTAINER=t10-dwh-pg bash docs/sprava/tools/export_analyza.sh
set -euo pipefail
CONTAINER="${CONTAINER:-t10-dwh-pg}"
OUT="$(dirname "$0")/../data"
mkdir -p "$OUT"
for v in v_qa_mesiac v_qb_december_den v_qc_den_mesto_zdroj v_qd_kedy_kupit v_qe_predstih_den_tyzdna \
         v_ls_qa_mesiac_kategoria v_ls_qb_dni_do_zaciatku v_ls_qc_drill_across v_ls_qd_simulacia \
         v_ext_qa_tim_mesiac_aerolinka v_ext_qb_drill_across_december v_ext_qc_spolocne_letiska v_ext_qd_divadlo v_ext_qe_predstih \
         v_ext_qf_balik_skupina2 \
         v_all_qa_mesiac v_all_qb_december_den v_all_qc_den_mesto_zdroj v_all_qd_kedy_kupit v_all_qe_predstih_den_tyzdna \
         v_all_qg_cena_predstavenia_predstih; do
  docker exec -i "$CONTAINER" psql -U postgres -d ticketlake -q -c "\copy (SELECT * FROM dwh.$v) TO STDOUT WITH CSV HEADER" > "$OUT/$v.csv"
  echo "$v: $(($(wc -l < "$OUT/$v.csv") - 1)) riadkov"
done

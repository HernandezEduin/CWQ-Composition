#!/usr/bin/env bash
# Reproduce the selected CWQ-Composition directional-hybrid + typed-CVT benchmark.
set -Eeuo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."

PYTHON="${PYTHON:-python}"
THREADS="${THREADS:-16}"
MEMORY="${MEMORY:-16GB}"
FREEBASE_GLOB="${FREEBASE_GLOB:-freebase/data/*.parquet}"

if [[ "${1:-}" == "--help" ]]; then
    cat <<'EOF'
Usage: bash scripts/reconstruct.sh [--parquet]
Inputs: ./source and ./freebase; generated artifacts: ./output; audit logs: ./logs.
Environment: PYTHON (python), THREADS (16), MEMORY (16GB),
FREEBASE_GLOB (freebase/data/*.parquet; quote when overriding).
No source downloads, installs, or deletion of existing results.
EOF
    exit 0
fi
EXPORT_PARQUET=0
if [[ $# == 1 && "$1" == "--parquet" ]]; then
    EXPORT_PARQUET=1
elif (( $# != 0 )); then
    echo "Unknown arguments; use --help." >&2; exit 2
fi

trap 'rc=$?; printf "\nReconstruction failed (exit %s) at line %s: %s\n" "$rc" "$LINENO" "$BASH_COMMAND" >&2; exit "$rc"' ERR

# Preflight before creating any output.
"$PYTHON" -u code/preflight.py "$FREEBASE_GLOB" "$THREADS"

run() {
    printf '\n========== %s ==========\n' "$1"
    shift
    "$PYTHON" -u "code/$1" "${@:2}"
}

run "01 | Prepare temporary QA" 01_prepare_qa.py \
    --source source --output output/qa_temp --logs logs

run "02a | Validate query grammar" 02a_extract_seeds.py \
    --qa output/qa_temp/cwq_qa_nhop.csv --logs logs --validate-only

run "02a | Extract native seeds and reference paths" 02a_extract_seeds.py \
    --qa output/qa_temp/cwq_qa_nhop.csv --freebase "$FREEBASE_GLOB" \
    --output output/seeds --logs logs --threads "$THREADS" --memory "$MEMORY" --names

run "02b | Extract observed traversal directions" 02b_extract_directional_seeds.py \
    --qa output/qa_temp/cwq_qa_nhop.csv --seeds output/seeds \
    --output output/seeds_directional --logs logs

run "03a | Expand bidirectionally to depth 3" 03a_expand_graph.py \
    --freebase "$FREEBASE_GLOB" --qa output/qa_temp/cwq_qa_nhop.csv \
    --seeds output/seeds --output output/expanded --logs logs --hops 3 \
    --threads "$THREADS" --memory "$MEMORY"

run "03b | Directional hybrid pruning (depth 3, threshold 80)" 03b_directional_prune.py \
    --expanded output/expanded --seeds output/seeds --directed-seeds output/seeds_directional \
    --policy hybrid --depths 3 --thresholds 80 \
    --output output/graph_directional_selected --logs logs/directional_selected \
    --threads "$THREADS" --memory "$MEMORY" --export-all

run "03c | Resolve multilingual metadata" 03c_graph_metadata.py \
    --freebase "$FREEBASE_GLOB" --variant output/graph_directional_selected/h3_t80 \
    --seeds output/seeds --initial-nodes output/qa_temp/node_data.csv \
    --output output/kg_pre_cvt --logs logs \
    --threads "$THREADS" --memory "$MEMORY"

run "04a | Verify QA paths against the pruned KG" 04a_verify_qa.py \
    --qa output/qa_temp/cwq_qa_nhop.csv --seeds output/seeds \
    --graph output/kg_pre_cvt --output output/qa_verified --logs logs

run "04b | Organize QA and remove train-overlapping test questions" 04b_organize_qa.py \
    --qa output/qa_verified/cwq_qa_nhop.csv \
    --output output/qa_clean --logs logs/qa_clean

# Stage 03d enriches the canonical KG and cleaned QA before optional export.
run "03d | Enrich typed CVTs and finalize Multi-Paths-Label" 03d_enrich_cvt.py \
    --freebase "$FREEBASE_GLOB" --manifest logs/02_freebase_manifest.json \
    --graph output/kg_pre_cvt --qa-dir output/qa_clean --seeds output/seeds \
    --output-graph output/kg \
    --output-qa output/qa --logs logs/cvt_enrichment \
    --threads "$THREADS" --memory "$MEMORY"

printf '\n========== Reference-run comparison ==========\n'
"$PYTHON" -u code/compare_reference.py

if (( EXPORT_PARQUET )); then
    run "04c | Export typed QA Parquet splits" 04c_export_parquet.py
fi
printf '\nReconstruction complete.\nBenchmark KG: output/kg/\nBenchmark QA: output/qa/\nAudit logs: logs/\n'

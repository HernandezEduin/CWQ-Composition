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
Usage: bash scripts/reconstruct.sh
Inputs: ./source and ./freebase; generated artifacts: ./output; audit logs: ./logs.
Environment: PYTHON (python), THREADS (16), MEMORY (16GB),
FREEBASE_GLOB (freebase/data/*.parquet; quote when overriding).
No source downloads, installs, or deletion of existing results.
EOF
    exit 0
fi
if (( $# != 0 )); then
    echo "Unknown arguments; use --help." >&2; exit 2
fi

trap 'rc=$?; printf "\nReconstruction failed (exit %s) at line %s: %s\n" "$rc" "$LINENO" "$BASH_COMMAND" >&2; exit "$rc"' ERR

# Preflight before creating any output.
"$PYTHON" - "$FREEBASE_GLOB" "$THREADS" <<'PY'
import glob, sys
from pathlib import Path
if sys.version_info < (3, 10):
    raise SystemExit("Python 3.10+ required")
try:
    import duckdb
except ImportError:
    raise SystemExit("Install requirements: python -m pip install -r requirements.txt")
print("Python:", sys.version.split()[0], "| DuckDB:", duckdb.__version__)
if duckdb.__version__ != "2.0.1":
    print("WARNING: reference run used DuckDB 2.0.1; results may differ.", file=sys.stderr)
try:
    assert int(sys.argv[2]) > 0
except (ValueError, AssertionError):
    raise SystemExit("THREADS must be a positive integer")
for split in ("train", "dev", "test"):
    candidates = [Path("source") / f"{prefix}_{split}.json"
                  for prefix in ("ComplexWebQuestions", "ComplexWebQuestion")]
    matches = [p for p in candidates if p.is_file()]
    if len(matches) != 1:
        raise SystemExit(f"Expected exactly one CWQ source JSON for {split}: {candidates}")
files = sorted(glob.glob(sys.argv[1]))
if not files or any(not Path(p).is_file() for p in files):
    raise SystemExit(f"No valid Freebase Parquet files: {sys.argv[1]}")
print(f"Freebase files: {len(files)}; {sum(Path(p).stat().st_size for p in files):,} bytes")
schema = set(duckdb.connect().read_parquet(files[0]).columns)
needed = {"subject", "predicate", "object", "object_type", "object_language", "object_datatype"}
if not needed <= schema:
    raise SystemExit(f"Missing Freebase columns: {sorted(needed - schema)}")
for script in ("cwq_common.py", "01_prepare_qa.py", "02a_extract_seeds.py",
               "02b_extract_directional_seeds.py", "03a_expand_graph.py",
               "03b_directional_prune.py", "03c_graph_metadata.py",
               "04a_finalize_qa.py", "04b_organize_qa.py", "03d_enrich_cvt.py"):
    if not (Path("code") / script).is_file():
        raise SystemExit(f"Missing required script: code/{script}")
for name in ("output", "logs"):
    p = Path(name)
    if p.is_symlink() or (p.exists() and (not p.is_dir() or any(p.iterdir()))):
        raise SystemExit(f"Refusing to overwrite existing results: {p}. Move the existing directory aside or use a fresh checkout.")
PY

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
    --output output/link_prediction_directional --logs logs \
    --threads "$THREADS" --memory "$MEMORY"

run "04a | Finalize path-verified QA" 04a_finalize_qa.py \
    --qa output/qa_temp/cwq_qa_nhop.csv --seeds output/seeds \
    --graph output/link_prediction_directional --output output/qa_final_directional --logs logs

run "04b | Organize QA and remove train-overlapping test questions" 04b_organize_qa.py \
    --qa output/qa_final_directional/cwq_qa_nhop.csv \
    --output output/qa_final_clean --logs logs/qa_final_clean

# Stage 03d depends on the finalized, cleaned QA, so it runs last.
run "03d | Enrich typed CVTs and synchronize Paths-Label" 03d_enrich_cvt.py \
    --freebase "$FREEBASE_GLOB" --manifest logs/02_freebase_manifest.json \
    --graph output/link_prediction_directional --qa-dir output/qa_final_clean --seeds output/seeds \
    --output-graph output/link_prediction_directional_typed_v2 \
    --output-qa output/qa_final_typed_v2 --logs logs/cvt_enrichment \
    --threads "$THREADS" --memory "$MEMORY"

printf '\n========== Reference-run comparison ==========\n'
"$PYTHON" - <<'PY'
import json
from pathlib import Path
actual = json.loads(Path("logs/cvt_enrichment/03d_summary.json").read_text())
expected = {"nodes":104638,"relations":450,"triples":673581,"qa_count":12032,
            "reference_paths":63588,"qa_answer_pairs":41399,"cvt_type_members":10340,
            "titles_changed":9354,"unnamed_after":17,
            "by_split":{"train":9746,"dev":1115,"test":1171},
            "triplets_sha256":"f6345b1fef2f36fd9e078d49149aca6a98271fcc528d9094c3c363ddc34a2057"}
mismatches = []
for key, value in expected.items():
    observed = actual.get(key)
    print(f"{key}: {observed} (reference: {value})")
    if observed != value:
        mismatches.append(key)
if mismatches:
    print("WARNING: reference-run differences:", ", ".join(mismatches))
    print("Inspect source manifests and audit logs before claiming exact reproduction.")
else:
    print("All selected reference-run checks match.")
Path("logs/reconstruction_reference_check.json").write_text(
    json.dumps({"expected":expected,"observed":{k:actual.get(k) for k in expected},
                "mismatches":mismatches},indent=2)+"\n")
PY
printf '\nReconstruction complete.\nFinal KG: output/link_prediction_directional_typed_v2/\nFinal QA: output/qa_final_typed_v2/\nAudit logs: logs/\n'

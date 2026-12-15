#!/usr/bin/env bash
# Place this file in scripts/. Download upstream data, not redistributed copies.
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."

PYTHON="${PYTHON:-python}"
HF_REVISION="${HF_REVISION:-937e218564dd99d0d0b9d35ef2229261eed2e6a1}"
MODE="${1:-all}"
case "$MODE" in
    all|freebase|cwq) ;;
    -h|--help)
        echo "Usage: bash scripts/download_data.sh [all|freebase|cwq]"
        echo "Optional: PYTHON, HF_REVISION, CWQ_ZIP, CWQ_URL"
        exit 0 ;;
    *) echo "Usage: $0 [all|freebase|cwq]" >&2; exit 2 ;;
esac

download_cwq() {
    "$PYTHON" -u code/download_cwq.py
}

download_freebase() {
    if ! command -v hf >/dev/null 2>&1; then
        echo 'Install requirements: python -m pip install -r requirements.txt' >&2
        return 1
    fi
    mkdir -p freebase
    echo "Downloading Freebase (revision $HF_REVISION; approximately 32.5 GB)."
    hf download CleverThis/freebase \
        --repo-type dataset \
        --revision "$HF_REVISION" \
        --include "data/*.parquet" \
        --local-dir ./freebase
    "$PYTHON" -u code/validate_freebase.py
}

# Check the smaller CWQ input first.
if [[ "$MODE" == all || "$MODE" == cwq ]]; then download_cwq; fi
if [[ "$MODE" == all || "$MODE" == freebase ]]; then download_freebase; fi

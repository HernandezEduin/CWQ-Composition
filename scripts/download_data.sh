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
        echo "Optional: PYTHON, HF_REVISION, CWQ_ZIP, CWQ_TRAIN_URL, CWQ_DEV_URL, CWQ_TEST_URL"
        exit 0 ;;
    *) echo "Usage: $0 [all|freebase|cwq]" >&2; exit 2 ;;
esac

download_cwq() {
    mkdir -p source
    export CWQ_TRAIN_URL="${CWQ_TRAIN_URL:-https://www.dropbox.com/sh/7pkwkrfnwqhsnpo/AAAIHeWX0cPpbpwK6w06BCxva/ComplexWebQuestions_train.json?dl=1}"
    export CWQ_DEV_URL="${CWQ_DEV_URL:-https://www.dropbox.com/sh/7pkwkrfnwqhsnpo/AADH8beLbOUWxwvY_K38E3ADa/ComplexWebQuestions_dev.json?dl=1}"
    export CWQ_TEST_URL="${CWQ_TEST_URL:-https://www.dropbox.com/sh/7pkwkrfnwqhsnpo/AABr4ysSy_Tg8Wfxww4i_UWda/ComplexWebQuestions_test.json?dl=1}"
    "$PYTHON" - "${CWQ_ZIP:-}" <<'PY'
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

source = Path("source")
expected = {"train": 27734, "dev": 3480, "test": 3475}
required = {"ID", "question", "machine_question", "sparql",
            "compositionality_type", "webqsp_ID", "webqsp_question"}
archive = Path(sys.argv[1]) if sys.argv[1] else None

def validate(path, split):
    with path.open(encoding="utf-8-sig") as f:
        rows = json.load(f)
    if not isinstance(rows, list) or len(rows) != expected[split]:
        raise ValueError(f"{path}: expected {expected[split]:,} {split} examples")
    ids = set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or not required <= row.keys():
            raise ValueError(f"{path}: invalid schema at row {i}")
        if not isinstance(row["ID"], str) or not row["ID"] or row["ID"] in ids:
            raise ValueError(f"{path}: invalid or duplicate ID at row {i}")
        ids.add(row["ID"])
        if split != "test" and not isinstance(row.get("answers"), list):
            raise ValueError(f"{path}: missing released answers at row {i}")
        if split == "test" and row.get("answers"):
            raise ValueError(f"{path}: nonempty test answers at row {i}; use the original release")
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    print(f"{split}: {len(rows):,} examples | SHA-256 {h.hexdigest()}", flush=True)

def candidates(split):
    return [source / f"{prefix}_{split}.json"
            for prefix in ("ComplexWebQuestions", "ComplexWebQuestion")]

try:
    missing = []
    for split in expected:
        matches = [p for p in candidates(split) if p.is_file()]
        if len(matches) > 1:
            raise ValueError(f"Ambiguous input files for {split}: {matches}")
        if matches:
            validate(matches[0], split)
            print(f"Keeping existing file: {matches[0]}", flush=True)
        else:
            missing.append(split)
    # Invalid or partial downloads never become source JSON files.
    with tempfile.TemporaryDirectory(prefix=".cwq-download-", dir=source) as tmp:
        staged = {}
        for split in missing:
            target = candidates(split)[0]
            part = Path(tmp) / target.name
            if archive is not None:
                with zipfile.ZipFile(archive) as z:
                    names = {p.name for p in candidates(split)}
                    matches = [m for m in z.infolist() if not m.is_dir()
                               and PurePosixPath(m.filename).name in names]
                    if len(matches) != 1:
                        raise ValueError(f"{archive}: expected one {split} JSON, found {len(matches)}")
                    # Read only the expected member, without extracting archive paths.
                    with z.open(matches[0]) as src, part.open("wb") as out:
                        shutil.copyfileobj(src, out)
            else:
                url = os.environ[f"CWQ_{split.upper()}_URL"]
                print(f"Downloading original CWQ {split}...", flush=True)
                subprocess.run(["curl", "--fail", "--location", "--retry", "3",
                                "--connect-timeout", "30", "--output", str(part), url],
                               check=True)
            validate(part, split)
            staged[split] = (part, target)
        for split, (part, target) in staged.items():
            if any(p.exists() for p in candidates(split)):
                raise ValueError(f"Input appeared during download: {target}")
            os.link(part, target)  # exclusive creation, no overwrite
    print("CWQ input ready: source/ (34,689 original questions).")
except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
    raise SystemExit(f"CWQ acquisition failed: {exc}\n"
                     "If Dropbox is unavailable, use CWQ_ZIP=/path/to/original-v1.1.zip")
PY
}

download_freebase() {
    if ! command -v hf >/dev/null 2>&1; then
        echo 'Install the HF CLI: python -m pip install -U huggingface_hub' >&2
        return 1
    fi
    mkdir -p freebase
    echo "Downloading Freebase (revision $HF_REVISION; approximately 32.5 GB)."
    hf download CleverThis/freebase \
        --repo-type dataset \
        --revision "$HF_REVISION" \
        --include "data/*.parquet" \
        --local-dir ./freebase
    "$PYTHON" - <<'PY'
from pathlib import Path
root = Path("freebase/data")
expected = {f"data-{i:05d}-of-00964.parquet" for i in range(964)}
actual = {p.name for p in root.glob("*.parquet")}
if expected != actual:
    raise SystemExit(f"Unexpected shard set: {len(actual)} files; "
                     f"missing={len(expected-actual)}, extra={len(actual-expected)}")
size = 0
for name in sorted(expected):
    path = root / name
    if not path.is_file() or path.stat().st_size < 12:
        raise SystemExit(f"Invalid shard: {path}")
    with path.open("rb") as f:
        start = f.read(4)
        f.seek(-4, 2)
        end = f.read(4)
    if start != b"PAR1" or end != b"PAR1":
        raise SystemExit(f"Invalid Parquet header/footer: {path}")
    size += path.stat().st_size
print(f"Freebase input ready: {len(expected):,} shards; {size:,} bytes.")
PY
}

# Check the smaller CWQ input first.
if [[ "$MODE" == all || "$MODE" == cwq ]]; then download_cwq; fi
if [[ "$MODE" == all || "$MODE" == freebase ]]; then download_freebase; fi

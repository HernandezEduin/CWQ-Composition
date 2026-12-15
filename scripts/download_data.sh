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
    mkdir -p source
    export CWQ_URL="${CWQ_URL:-https://www.dropbox.com/scl/fo/nqujvpg2gc4y0ozkw3wgr/AOzjVEsdUhv2Fx2pamfJlSw?rlkey=746t7xehfqxf1zr867nxiq8aq&dl=1}"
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
archive = Path(sys.argv[1]).expanduser() if sys.argv[1] else None
# Reuse the archive created by the documented manual curl command, if present.
if archive is None and Path("CWQ_V1_1.zip").is_file():
    archive = Path("CWQ_V1_1.zip")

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
    # Download once, only if at least one split is missing. Extract by basename
    # into a staging directory rather than trusting paths inside the archive.
    if missing:
        with tempfile.TemporaryDirectory(prefix=".cwq-download-", dir=source) as tmp:
            tmp = Path(tmp)
            if archive is None:
                archive = tmp / "CWQ_V1_1.zip"
                print("Downloading original CWQ v1.1 ZIP...", flush=True)
                subprocess.run(["curl", "--fail", "--location", "--retry", "3",
                                "--connect-timeout", "30", "--output", str(archive),
                                os.environ["CWQ_URL"]], check=True)
            else:
                print(f"Using local CWQ archive: {archive}", flush=True)

            def members_for(z, split):
                names = {p.name for p in candidates(split)}
                return [m for m in z.infolist() if not m.is_dir()
                        and PurePosixPath(m.filename).name in names]

            def extract_splits(z, staged):
                for split in missing:
                    matches = members_for(z, split)
                    if len(matches) != 1:
                        raise ValueError(f"{archive}: expected one {split} JSON, found {len(matches)}")
                    target = candidates(split)[0]
                    part = tmp / target.name
                    with z.open(matches[0]) as src, part.open("wb") as out:
                        shutil.copyfileobj(src, out)
                    validate(part, split)
                    staged[split] = (part, target)

            staged = {}
            with zipfile.ZipFile(archive) as z:
                # Dropbox folder archives may wrap the release in a nested ZIP.
                # Prefer direct JSON members, including files in subdirectories.
                if any(members_for(z, split) for split in expected):
                    extract_splits(z, staged)
                else:
                    nested = [m for m in z.infolist() if not m.is_dir()
                              and PurePosixPath(m.filename).name.lower().replace("_", "").replace("-", "")
                              in {"cwqv11.zip", "cwqv1.1.zip", "complexwebquestionsv11.zip",
                                  "complexwebquestionsv1.1.zip", "complexwebquestionv11.zip",
                                  "complexwebquestionv1.1.zip"}]
                    if len(nested) != 1:
                        raise ValueError(f"{archive}: no CWQ JSON members and expected one named CWQ v1.1 ZIP, found {len(nested)}")
                    inner = tmp / "nested-release.zip"
                    with z.open(nested[0]) as src, inner.open("wb") as out:
                        shutil.copyfileobj(src, out)
                    with zipfile.ZipFile(inner) as inner_zip:
                        extract_splits(inner_zip, staged)
            # Publish only after all missing splits have passed validation.
            for split, (part, target) in staged.items():
                if any(p.exists() or p.is_symlink() for p in candidates(split)):
                    raise ValueError(f"Input appeared during download: {target}")
                os.link(part, target)  # exclusive creation, no overwrite
    print("CWQ input ready: source/ (34,689 original questions).")
except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
    raise SystemExit(f"CWQ acquisition failed: {exc}\n"
                     "If Dropbox is unavailable, use CWQ_ZIP=/path/to/CWQ_V1_1.zip or override CWQ_URL")
PY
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

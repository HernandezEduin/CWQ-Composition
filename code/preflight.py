#!/usr/bin/env python3
"""Check reconstruction prerequisites before creating any outputs."""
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
               "04a_verify_qa.py", "04b_organize_qa.py", "03d_enrich_cvt.py",
               "compare_reference.py"):
    if not (Path("code") / script).is_file():
        raise SystemExit(f"Missing required script: code/{script}")
for name in ("output", "logs"):
    p = Path(name)
    if p.is_symlink() or (p.exists() and (not p.is_dir() or any(p.iterdir()))):
        raise SystemExit(f"Refusing to overwrite existing results: {p}. Move the existing directory aside or use a fresh checkout.")

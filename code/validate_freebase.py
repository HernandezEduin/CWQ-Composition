#!/usr/bin/env python3
"""Validate the downloaded Freebase shard inventory and Parquet signatures."""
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

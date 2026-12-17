#!/usr/bin/env python3
"""Optional stage 04c: export the completed navigation QA as typed split Parquet."""
import argparse
import csv
import hashlib
import json
import sys
import tempfile
from pathlib import Path

SCHEMA = [
    ("Question-Number", "BIGINT"),
    ("Reference-ID", "VARCHAR"),
    ("Question", "VARCHAR"),
    ("Source", "VARCHAR"),
    ("Source-Entity", "VARCHAR"),
    ("Answer", "VARCHAR[]"),
    ("Answer-Entity", "VARCHAR[]"),
    ("Direction", "VARCHAR[]"),
    ("Rel-Key", "VARCHAR[]"),
    ("Hops", "BIGINT"),
    ("SplitLabel", "VARCHAR"),
    ("Multi-Paths", "VARCHAR[][][][]"),
    ("Multi-Paths-Label", "VARCHAR[][][][]"),
    ("Path-Count", "BIGINT"),
    ("Answer-Count", "BIGINT"),
]
FIELDS = [name for name, _ in SCHEMA]
SPLITS = ("train", "dev", "test")

def sha(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
        return h.hexdigest()

def identifier(name):
    return '"' + name.replace('"', '""') + '"'

def literal(value):
    return "'" + str(value).replace("'", "''") + "'"

def strings(value, depth):
    if depth == 0:
        return isinstance(value, str)
    return isinstance(value, list) and all(strings(x, depth - 1) for x in value)

def read_qa(path):
    csv.field_size_limit(sys.maxsize)
    groups = {split: [] for split in SPLITS}
    refs, numbers = set(), set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError(f"Expected completed Stage 03d QA schema; got {reader.fieldnames}")
        for line, row in enumerate(reader, 2):
            if None in row or any(row[k] is None for k in FIELDS):
                raise ValueError(f"Malformed CSV record {line}")
            parsed = {}
            for name, dtype in SCHEMA:
                value = row[name]
                if dtype == "BIGINT":
                    parsed[name] = int(value)
                elif dtype.endswith("[]"):
                    parsed[name] = json.loads(value)
                    if not strings(parsed[name], dtype.count("[]")):
                        raise ValueError(f"Invalid nested string list in {name}, record {line}")
                else:
                    parsed[name] = value
            q = parsed
            ref, number, split = q["Reference-ID"], q["Question-Number"], q["SplitLabel"]
            if not ref or ref in refs or number <= 0 or number in numbers or split not in groups:
                raise ValueError(f"Invalid/duplicate identifier or split at record {line}: {ref}")
            refs.add(ref)
            numbers.add(number)
            n = q["Hops"]
            if n <= 0 or len(q["Direction"]) != n or len(q["Rel-Key"]) != n:
                raise ValueError(f"Invalid hop count: {ref}")
            if (q["Answer-Count"] <= 0 or len(q["Answer"]) != q["Answer-Count"]
                    or len(q["Answer-Entity"]) != q["Answer-Count"]
                    or q["Path-Count"] <= 0 or len(q["Multi-Paths"]) != 1
                    or len(q["Multi-Paths-Label"]) != 1
                    or len(q["Multi-Paths"][0]) != q["Path-Count"]
                    or len(q["Multi-Paths-Label"][0]) != q["Path-Count"]):
                raise ValueError(f"Invalid answer/path counts: {ref}")
            for paths in (q["Multi-Paths"][0], q["Multi-Paths-Label"][0]):
                if any(len(p) != n or any(len(t) != 3 for t in p) for p in paths):
                    raise ValueError(f"Invalid path shape: {ref}")
            groups[split].append(tuple(q[k] for k in FIELDS))
    if not refs:
        raise ValueError("Input QA is empty")
    return groups

def export(qa, output, report):
    import duckdb
    qa, output, report = map(Path, (qa, output, report))
    if output.is_symlink() or (output.exists() and (not output.is_dir() or any(output.iterdir()))):
        raise ValueError(f"Output must be empty or absent: {output}")
    if report.exists() or report.is_symlink():
        raise ValueError(f"Report already exists: {report}")
    if report.resolve() == qa.resolve() or report.resolve().is_relative_to(output.resolve()):
        raise ValueError("Report must be separate from input and Parquet directory")
    before = sha(qa)
    groups = read_qa(qa)
    output.parent.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    stats = {"input": str(qa), "input_sha256": before,
             "schema": dict(SCHEMA), "compression": "zstd", "splits": {}}
    columns = ", ".join(identifier(k) for k in FIELDS)
    definition = ", ".join(f"{identifier(k)} {t} NOT NULL" for k, t in SCHEMA)
    # Stage all three files before publishing any of them.
    with tempfile.TemporaryDirectory(prefix=".qa-parquet-", dir=output.parent) as tmp:
        with duckdb.connect(":memory:") as db:
            db.execute(f"CREATE TABLE qa (_row BIGINT NOT NULL, {definition})")
            placeholders = ", ".join("?" for _ in range(len(FIELDS) + 1))
            for split, rows in groups.items():
                db.execute("DELETE FROM qa")
                if rows:
                    db.executemany(f"INSERT INTO qa VALUES ({placeholders})",
                                   [(i, *row) for i, row in enumerate(rows)])
                dest = Path(tmp) / f"{split}.parquet"
                db.execute(f"COPY (SELECT {columns} FROM qa ORDER BY _row) TO "
                           f"{literal(dest)} (FORMAT PARQUET, COMPRESSION ZSTD)")
                # Read the real Parquet back: compare schema, values and row order.
                rel = db.read_parquet(str(dest))
                if rel.columns != FIELDS or [str(t) for t in rel.types] != [t for _, t in SCHEMA]:
                    raise ValueError(f"Parquet schema mismatch: {split}")
                if rel.fetchall() != rows:
                    raise ValueError(f"Parquet round-trip mismatch: {split}")
                stats["splits"][split] = {"rows": len(rows), "file": f"{split}.parquet",
                                          "sha256": sha(dest), "bytes": dest.stat().st_size}
        if sha(qa) != before:
            raise ValueError("Input CSV changed during export")
        output.mkdir(parents=True, exist_ok=True)
        if any(output.iterdir()):
            raise ValueError(f"Output appeared during export: {output}")
        # Exclusive links prevent overwriting files, even on concurrent runs.
        for split in SPLITS:
            (output / f"{split}.parquet").hardlink_to(Path(tmp) / f"{split}.parquet")
    stats["total_rows"] = sum(len(rows) for rows in groups.values())
    stats["round_trip_verified"] = True
    with report.open("x", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    for split, details in stats["splits"].items():
        print(f"{split}: {details['rows']:,} QA instances -> {output / details['file']}")
    print(f"Parquet export verified: {stats['total_rows']:,} rows; report: {report}")
    return stats

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--qa", type=Path, default=Path("output/qa/cwq_qa_nhop.csv"))
    p.add_argument("--output", type=Path, default=Path("output/qa/parquet"))
    p.add_argument("--report", type=Path, default=Path("logs/04c_parquet_summary.json"))
    a = p.parse_args()
    export(a.qa, a.output, a.report)

if __name__ == "__main__":
    main()

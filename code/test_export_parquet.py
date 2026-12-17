#!/usr/bin/env python3
"""Offline regression for typed Parquet split export."""
import csv
import importlib.util
import json
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location("export_qa", Path(__file__).with_name("04c_export_parquet.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        qa, out, report = root / "qa.csv", root / "parquet", root / "logs" / "summary.json"
        def row(i, split):
            return [i, f"q{i}", 'Question, "quoted"\nsecond line', "Topic", "m.a",
                    json.dumps(["Answer", "Answer"]), json.dumps(["m.b", "m.c"]),
                    json.dumps(["<-", "->"]), json.dumps(["r.a", "r.b"]), 2, split,
                    json.dumps([[[["m.x", "r.a", "m.a"], ["m.x", "r.b", end]]
                                for end in ("m.b", "m.c")]]),
                    json.dumps([[[["CVT (Performance)", "r.a", "Topic"],
                                 ["CVT (Performance)", "r.b", "Answer"]]] * 2]),
                    2, 2]
        with qa.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(m.FIELDS)
            w.writerows(row(i, split) for i, split in enumerate(("train", "test", "dev", "train"), 1))
        groups = m.read_qa(qa)
        assert len(groups["train"][0][m.FIELDS.index("Multi-Paths")]) == 1
        assert len(groups["train"][0][m.FIELDS.index("Multi-Paths")][0]) == 2
        stats = m.export(qa, out, report)
        assert stats["total_rows"] == 4 and stats["round_trip_verified"]
        assert {s: v["rows"] for s, v in stats["splits"].items()} == {"train": 2, "dev": 1, "test": 1}
        assert set(p.name for p in out.iterdir()) == {"train.parquet", "dev.parquet", "test.parquet"}
        try:
            m.export(qa, out, report)
        except ValueError:
            pass
        else:
            raise AssertionError("Existing output was not rejected")
    print("PASS: typed nested paths, split assignment, round trip and overwrite protection")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Offline CWQ extraction regression tests using small synthetic archives."""
import importlib.util
import io
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("download_cwq", Path(__file__).with_name("download_cwq.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
README = b"Original CWQ README\r\n"
SPLITS = ("train", "dev", "test")

def members():
    data = {"release/README.txt": README}
    for split in SPLITS:
        row = {key: "fixture" for key in m.required}
        row["ID"] = split
        if split != "test":
            row["answers"] = []
        data[f"release/ComplexWebQuestions_{split}.json"] = json.dumps([row]).encode()
    return data

def write_zip(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)

def run(archive):
    with patch.object(sys, "argv", ["download_cwq.py", "--archive", str(archive)]), \
         patch.object(m, "expected", dict.fromkeys(SPLITS, 1)), \
         patch.object(m.subprocess, "run", side_effect=AssertionError("Unexpected download")):
        m.main()

def main():
    for nested in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            original = Path.cwd()
            try:
                os.chdir(tmp)
                archive = Path("CWQ_V1_1.zip")
                entries = members()
                if nested:
                    buffer = io.BytesIO()
                    write_zip(buffer, entries)
                    entries = {"outer/ComplexWebQuestions_V1_1.zip": buffer.getvalue()}
                write_zip(archive, entries)
                run(archive)
                source = Path("source")
                assert (source / "README.txt").read_bytes() == README
                json_files = sorted(source.glob("*.json"))
                assert len(json_files) == 3
                snapshot = {p.name: p.read_bytes() for p in json_files}
                # README-only retry must not overwrite or re-extract JSON files.
                (source / "README.txt").unlink()
                run(archive)
                assert (source / "README.txt").read_bytes() == README
                assert {p.name: p.read_bytes() for p in json_files} == snapshot
                (source / "README.txt").write_bytes(b"Existing local README")
                run(archive)
                assert (source / "README.txt").read_bytes() == b"Existing local README"
                assert archive.exists()
            finally:
                os.chdir(original)
    print("PASS: direct/nested CWQ ZIP, README-only extraction, existing file preservation")

if __name__ == "__main__":
    main()

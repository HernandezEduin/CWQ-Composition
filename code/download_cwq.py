#!/usr/bin/env python3
"""Download and extract original CWQ v1.1 questions and README safely."""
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
expected = {"train": 27639, "dev": 3519, "test": 3531}
reference_sha256 = {
    "train": "5d88a0b20afadcff10b275113074068b086871fa6698a68022d2dc40ce75d10e",
    "dev": "9f57bb8744b8a646b2c16cf555e72b75e70b334b3dba7205e78baf69658f741d",
    "test": "273b65df352d65729609b9009eb8bd5ab3da312578129c20d782d07befb14404",
}
required = {"ID", "question", "machine_question", "sparql",
            "compositionality_type", "webqsp_ID", "webqsp_question"}
import argparse

DEFAULT_URL = "https://www.dropbox.com/scl/fo/nqujvpg2gc4y0ozkw3wgr/AOzjVEsdUhv2Fx2pamfJlSw?rlkey=746t7xehfqxf1zr867nxiq8aq&dl=1"

def parse_args():
    p = argparse.ArgumentParser(description="Acquire and validate original CWQ v1.1 questions")
    p.add_argument("--archive", default=os.environ.get("CWQ_ZIP", ""), help="Use an existing ZIP")
    p.add_argument("--url", default=os.environ.get("CWQ_URL") or DEFAULT_URL, help="Original ZIP URL")
    return p.parse_args()

def validate(path, split):
    with path.open(encoding="utf-8-sig") as f:
        rows = json.load(f)
    if not isinstance(rows, list):
        raise ValueError(f"{path}: expected a JSON list, got {type(rows).__name__}")
    if len(rows) != expected[split]:
        raise ValueError(f"{path}: expected {expected[split]:,} {split} examples, found {len(rows):,}")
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
    digest = h.hexdigest()
    print(f"{split}: {len(rows):,} examples | SHA-256 {digest}", flush=True)
    if digest != reference_sha256[split]:
        print(f"WARNING: {split} SHA-256 differs from the reference build; inspect source version before claiming exact reproduction.", file=sys.stderr)

def candidates(split):
    return [source / f"{prefix}_{split}.json"
            for prefix in ("ComplexWebQuestions", "ComplexWebQuestion")]


def main():
    try:
        source.mkdir(parents=True, exist_ok=True)
        args = parse_args()
        archive = Path(args.archive).expanduser() if args.archive else None
        if archive is None:
            archive = next((p for p in (Path("CWQ_V1_1.zip"), source / "CWQ_V1_1.zip") if p.is_file()), None)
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
        readme = source / "README.txt"
        readme_missing = not readme.is_file()
        if readme_missing and (readme.exists() or readme.is_symlink()):
            raise ValueError(f"Invalid README destination: {readme}")
        if not readme_missing:
            print(f"Keeping existing file: {readme}", flush=True)
        # Download once, only if a split or the upstream README is missing.
        # Extract by basename rather than trusting paths inside the archive.
        if missing or readme_missing:
            with tempfile.TemporaryDirectory(prefix=".cwq-download-", dir=source) as tmp:
                tmp = Path(tmp)
                if archive is None:
                    part_zip = tmp / "CWQ_V1_1.zip"
                    print("Downloading original CWQ v1.1 ZIP...", flush=True)
                    subprocess.run(["curl", "--fail", "--location", "--retry", "3",
                                    "--connect-timeout", "30", "--output", str(part_zip),
                                    args.url], check=True)
                    if not zipfile.is_zipfile(part_zip):
                        raise ValueError("Downloaded file is not a ZIP archive")
                    archive = source / "CWQ_V1_1.zip"
                    os.link(part_zip, archive)  # Keep the archive for retries; never overwrite.
                    print(f"Saved CWQ archive: {archive}", flush=True)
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

                def readme_members(z):
                    return [m for m in z.infolist() if not m.is_dir()
                            and PurePosixPath(m.filename).name.casefold() == "readme.txt"]

                def extract_readme(z, staged, fallback=None):
                    if not readme_missing:
                        return
                    matches = readme_members(z)
                    if not matches and fallback is not None:
                        z = fallback
                        matches = readme_members(z)
                    if len(matches) != 1:
                        raise ValueError(f"{archive}: expected one README.txt, found {len(matches)}")
                    part = tmp / readme.name
                    with z.open(matches[0]) as src, part.open("wb") as out:
                        shutil.copyfileobj(src, out)
                    if part.stat().st_size == 0:
                        raise ValueError(f"{archive}: empty README.txt")
                    staged["readme"] = (part, readme)

                staged = {}
                with zipfile.ZipFile(archive) as z:
                    # Dropbox folder archives may wrap the release in a nested ZIP.
                    # Prefer direct JSON members, including files in subdirectories.
                    if any(members_for(z, split) for split in expected):
                        extract_splits(z, staged)
                        extract_readme(z, staged)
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
                            extract_readme(inner_zip, staged, fallback=z)
                # Publish only after all missing members have been staged and validated.
                for key, (part, target) in staged.items():
                    destinations = [readme] if key == "readme" else candidates(key)
                    if any(p.exists() or p.is_symlink() for p in destinations):
                        raise ValueError(f"Input appeared during download: {target}")
                    os.link(part, target)  # exclusive creation, no overwrite
                    print(f"Extracted: {target}", flush=True)
        print("CWQ input ready: source/ (34,689 original questions and README.txt).")
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"CWQ acquisition failed: {exc}\n"
                         "If Dropbox is unavailable, use CWQ_ZIP=/path/to/CWQ_V1_1.zip or override CWQ_URL")

if __name__ == "__main__":
    main()

# Setup and upstream data

[Home](../README.md) · [Documentation index](README.md)

- Linux or another Bash-compatible environment; Python 3.10 or later.
- DuckDB **2.0.1**, the version recorded in the successful reference run.
- Reference execution settings: 16 DuckDB threads and a 16 GB DuckDB memory
  limit. This is not a bound on total process memory. Allow substantial disk
  space for intermediate DuckDB databases, Parquet exports and spill files
  beyond the approximately 32.48 GB input dump. No GPU is required.
- Obtain the two upstream datasets independently and comply with their terms.

Extract the inputs into the repository root:

```text
cwq_composition/
├── code/
│   ├── cwq_common.py
│   ├── download_cwq.py
│   ├── validate_freebase.py
│   ├── preflight.py
│   ├── compare_reference.py
│   ├── 01_prepare_qa.py
│   ├── 02a_extract_seeds.py
│   ├── 02b_extract_directional_seeds.py
│   ├── 03a_expand_graph.py
│   ├── 03b_directional_prune.py
│   ├── 03c_graph_metadata.py
│   ├── 03d_enrich_cvt.py
│   ├── 04a_verify_qa.py
│   ├── 04b_organize_qa.py
│   ├── 04c_export_parquet.py
│   └── test_*.py
├── scripts/
│   ├── download_data.sh
│   └── reconstruct.sh
├── source/
│   ├── ComplexWebQuestions_train.json
│   ├── ComplexWebQuestions_dev.json
│   ├── ComplexWebQuestions_test.json
│   └── README.txt
├── freebase/
│   └── data/
│       └── *.parquet
├── output/               # Created by reconstruction (ignored)
├── logs/                 # Created by reconstruction (ignored)
├── requirements.txt
└── README.md
```

The singular `ComplexWebQuestion_*.json` spelling is also supported; provide
exactly one file for each split. Test answer annotations must be withheld, as
in the original CWQ release.

Freebase input: [CleverThis/freebase](https://huggingface.co/datasets/CleverThis/freebase).
The reference snapshot contained 964 Parquet files (32,476,432,840 bytes in total).
The RDF columns are `subject`, `predicate`, `object`, `object_type`,
`object_datatype` and `object_language`. RDF resources use the namespace
`http://rdf.freebase.com/ns/`; the scripts expect `uri` and `literal` object
types. If the shards are directly inside `freebase/`, override the glob as
shown in the execution settings below.

CWQ source: [ComplexWebQuestions](https://www.tau-nlp.sites.tau.ac.il/compwebq),
version 1.1, released 2018-06-29. Use the original question JSON files, not a
third-party preprocessed dataset. The reference files had the following SHA-256
fingerprints:

| Split | SHA-256 |
|---|---|
| Train | `5d88a0b20afadcff10b275113074068b086871fa6698a68022d2dc40ce75d10e` |
| Dev | `9f57bb8744b8a646b2c16cf555e72b75e70b334b3dba7205e78baf69658f741d` |
| Test | `273b65df352d65729609b9009eb8bd5ab3da312578129c20d782d07befb14404` |

The source manifest records Parquet file paths and sizes, not content hashes.
For a publication-quality reproduction, record the upstream snapshot revision
and/or compute SHA-256 hashes of all shards separately. Different local
absolute paths may change manifest hashes even for identical source content.

## Download inputs

The downloader uses the `hf` command provided by `huggingface_hub` (installed by `requirements.txt`). Install `curl` using your system package manager if downloading the CWQ ZIP.

```bash
python -m pip install -r requirements.txt
bash ./scripts/download_data.sh          # Both datasets
bash ./scripts/download_data.sh freebase # Freebase only
bash ./scripts/download_data.sh cwq      # CWQ only
```

Freebase defaults to revision `937e218564dd99d0d0b9d35ef2229261eed2e6a1` of `CleverThis/freebase`; override with `HF_REVISION` if needed. The downloader checks the expected 964 shards and their Parquet headers/footers. The revision has not been independently proven byte-identical to the reference-run snapshot.

CWQ acquisition checks the original split counts (27,639 train, 3,519 dev, 3,531 test), question IDs and expected fields. It preserves existing valid files. The downloader fetches the [original CWQ v1.1 Dropbox ZIP](https://www.dropbox.com/scl/fo/nqujvpg2gc4y0ozkw3wgr/AOzjVEsdUhv2Fx2pamfJlSw?rlkey=746t7xehfqxf1zr867nxiq8aq&dl=1) once, only when a split or the upstream README is missing. It extracts the three required question JSON files and the original `README.txt`, including files in nested directories or a recognized nested v1.1 ZIP. The README is copied byte-for-byte into `source/README.txt` and existing files are preserved. No other archive members are installed. The downloaded archive is retained at `source/CWQ_V1_1.zip` so extraction can be retried without another download. Existing archives at the repository root or under `source/` are reused and preserved. The script reports actual counts on mismatch and warns if a split's SHA-256 differs from the recorded reference fingerprint. You can also specify a local archive explicitly:

```bash
CWQ_ZIP=/path/to/CWQ_V1_1.zip bash ./scripts/download_data.sh cwq
```

Only the question JSON files are needed for reconstruction; the original README is retained for provenance and attribution. Web snippets are not extracted. Optional `CWQ_URL` overrides the ZIP download URL. `CWQ_ZIP` takes precedence over automatic downloading. The previous individual split URLs are no longer used.

The Bash entry points orchestrate commands; Python implementation lives in `code/` (`download_cwq.py`, `validate_freebase.py`, `preflight.py`, and `compare_reference.py`).

## Running the pipeline

From the repository root, install the dependencies. If the inputs have not yet been downloaded, use the optional downloader:

```bash
python -m pip install -r requirements.txt

# Optional: acquire upstream inputs independently.
# bash ./scripts/download_data.sh
# CWQ_ZIP=/path/to/CWQ_V1_1.zip bash ./scripts/download_data.sh cwq

# Lightweight local regression tests (no full RDF dump required).
python code/test_core.py
python code/test_stage3d.py
python code/test_download_cwq.py
python code/test_export_parquet.py

# Run the full selected construction.
bash ./scripts/reconstruct.sh
```

The runner does not download anything, install dependencies automatically,
modify source files, or delete previous results. Run from a fresh checkout
with empty or absent `output/` and `logs/` directories. Each stage stops on error.
The Bash entry points resolve the repository root automatically; run individual
Python commands from that root. All intermediate and final construction artifacts
are under `output/`; audit logs remain in the top-level `logs/` directory.
If an execution fails, retain its logs for diagnosis and rerun the failed stage
manually after moving its partial output aside, or reproduce in a fresh checkout.
For an existing checkout with older root-level outputs, keep or archive those
artifacts locally. The runner does not migrate them automatically. Move any
existing `logs/` directory aside before a full fresh run.

Optional execution settings:

```bash
THREADS=8 MEMORY=8GB bash ./scripts/reconstruct.sh

# If the Parquet files are directly under ./freebase:
FREEBASE_GLOB="freebase/*.parquet" bash ./scripts/reconstruct.sh
```

The default executable is `python`; set `PYTHON=python3` or an absolute
interpreter path if necessary. `FREEBASE_GLOB` must remain a single quoted glob.
The DuckDB pin reflects the recorded environment; if unavailable for your
platform, install a compatible version explicitly and verify all reference
checks rather than assuming byte-identical results.

## Optional split Parquet files

Run `python code/04c_export_parquet.py` on an existing completed reconstruction, or add `--parquet` to `bash ./scripts/reconstruct.sh` for a fresh run. See [Parquet export](parquet-export.md).

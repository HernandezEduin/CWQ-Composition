# Optional QA Parquet export (04c)

[Home](../README.md) · [Documentation index](README.md)

Stage 04c exports the completed primary QA CSV **after Stage 03d** so that CVT titles and path labels match the benchmark KG. It is optional and does not modify the CSVs, graph, supplementary annotations or splits. It uses the existing DuckDB dependency.

From the repository root:

```bash
python code/04c_export_parquet.py
# Alternatively, for a fresh reconstruction:
bash ./scripts/reconstruct.sh --parquet
```

Custom input/output paths:

```bash
python code/04c_export_parquet.py \
    --qa output/qa/cwq_qa_nhop.csv \
    --output output/qa/parquet \
    --report logs/04c_parquet_summary.json
```

| File | Reference QA count |
|---|---:|
| `output/qa/parquet/train.parquet` | 9,746 |
| `output/qa/parquet/dev.parquet` | 1,115 |
| `output/qa/parquet/test.parquet` | 1,171 |

Counts are observed from the input, not hard-coded export targets. All 15 primary fields are preserved, including `SplitLabel`. The integer fields `Question-Number`, `Hops`, `Path-Count` and `Answer-Count` use BIGINT; `Answer`, `Answer-Entity`, `Direction`, and `Rel-Key` use lists of strings; `Multi-Paths` and `Multi-Paths-Label` use four nested list levels (group, path, hop, string components). Each row has one outer group containing all reference paths. Other columns use strings. The lists are native Parquet values, not JSON strings. Compression is Zstandard.

All three files are read back and compared with the parsed CSV records, including ordering, nested values and schema. The summary in `logs/04c_parquet_summary.json` records input and output hashes, row counts and the round-trip result. Existing Parquet output or report files are not overwritten.

These exports are generated locally and remain subject to the same [upstream licensing terms](licensing.md) as the CSVs. No supplementary annotations are exported.

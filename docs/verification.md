# Logs and verification

[Home](../README.md) · [Documentation index](README.md)

All outputs are local under `output/`. The top-level `logs/` includes the source manifests, excluded queries,
answer recovery and provenance, pruning diagnostics, title provenance,
cross-split duplicates, removed test records, family-size changes, path flags
and CVT schema-resolution records. Key summaries:

```text
logs/01_summary.json
logs/02_freebase_manifest.json
logs/04_summary.json
logs/qa_final_clean/04b_summary.json
logs/cvt_enrichment/03d_schema_resolution.json
logs/cvt_enrichment/03d_summary.json
logs/reconstruction_reference_check.json
```

Per-stage summaries are also stored in the output directories. Scratch data
is retained for reproducibility and troubleshooting; remove only after
successful validation and only if no longer needed. Keep the code revision,
source revision and local run logs with any reported experimental results.

The packaging tests check Bash syntax, the supported query grammar and
Python-only QA finalization with synthetic exports, and CVT schema-ID
resolution and path-label synchronization. These are not a replacement for
executing the full DuckDB pipeline on the original data.

# Reconstruction pipeline

[Home](../README.md) · [Documentation index](README.md)

| Execution order | Script | Output |
|---|---|---|
| 1 | `code/01_prepare_qa.py` | `output/qa_temp/` |
| 2 | `code/02a_extract_seeds.py` | `output/seeds/` |
| 3 | `code/02b_extract_directional_seeds.py` | `output/seeds_directional/` |
| 4 | `code/03a_expand_graph.py` | `output/expanded/` |
| 5 | `code/03b_directional_prune.py` | `output/graph_directional_selected/h3_t80/` |
| 6 | `code/03c_graph_metadata.py` | `output/kg_pre_cvt/` |
| 7 | `code/04a_verify_qa.py` | `output/qa_verified/` |
| 8 | `code/04b_organize_qa.py` | `output/qa_clean/` |
| 9 | `code/03d_enrich_cvt.py` | `output/kg/`, `output/qa/` |
| 10 (optional) | `code/04c_export_parquet.py` | `output/qa/parquet/` |

Stage 03d runs **after** 04b because it synchronizes metadata with cleaned QA.
The selected graph is the union of the depth-3 frequency-pruned graph
(threshold 80) and the observed directional seed-relation neighborhoods.
No action cap, random sampling, synthetic inverse triples or CVT collapse is
used in construction.

## Stage documentation

All commands in the linked stage guides assume the repository root as the working directory.

- [01 — Temporary QA](qa-preparation.md)
- [02a/02b — Native and directional seeds](seed-extraction.md)
- [03a/03b — Expansion and directional hybrid pruning](graph-construction.md)
- [03c — Multilingual metadata](entity-metadata.md#stage-03c-multilingual-canonical-metadata)
- [04a/04b — QA verification and organization](qa-verification.md)
- [03d — Type-aware CVT labels](entity-metadata.md#stage-03d-type-aware-cvt-metadata-and-path-labels)

- [04c — Optional QA Parquet export](parquet-export.md)

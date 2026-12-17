# Multilingual metadata and type-aware CVT enrichment

[Home](../README.md) · [Documentation index](README.md)

## Stage 03c: Multilingual canonical metadata

```bash
python -u code/03c_graph_metadata.py \
    --freebase "freebase/data/*.parquet" \
    --variant output/graph_directional_selected/h3_t80 \
    --seeds output/seeds --initial-nodes output/qa_temp/node_data.csv \
    --output output/kg_pre_cvt --logs logs \
    --threads 16 --memory 16GB
```

Keep native MID identity. Prefer English official `type.object.name`
(`en` or `en-*`), then other official names, then provisional QA titles,
then the MID. Ties are resolved deterministically. Distinct alternative
names and aliases are stored as pipe-separated strings; aliases containing
literal pipes are recorded in an audit rather than silently corrupted.
Duplicate display titles do not merge entities. Relations retain their
native predicates as IDs and titles.

This is the pre-CVT-label graph and can be retained as a MID-only
observation control for unnamed entities.

## Stage 03d: Type-aware CVT metadata and path labels

Run this stage **after** [QA verification and organization](qa-verification.md).

```bash
python -u code/03d_enrich_cvt.py \
    --freebase "freebase/data/*.parquet" \
    --manifest logs/02_freebase_manifest.json \
    --graph output/kg_pre_cvt --qa-dir output/qa_clean --seeds output/seeds \
    --output-graph output/kg \
    --output-qa output/qa --logs logs/cvt_enrichment \
    --threads 16 --memory 16GB
```

Compound Value Types (CVTs) are identified by explicit mediator declarations
(`freebase.type_hints.mediator`) and type membership (`type.object.type`).
The corrected extractor resolves type MIDs and schema IDs through
`type.object.id` before matching. An unnamed node is not assumed to be a CVT.
Zero resolved CVT matches cause an error rather than a silent no-op.

Unnamed confirmed CVTs receive labels of the form
`CVT (Government Position Held)`; multiple confirmed mediator types
are listed deterministically (e.g., `CVT (Government Position Held; Marriage)`).
Generated titles do not contain MIDs and may be shared by multiple entities;
the separate `MID` column remains the unique identity. Existing official names remain unchanged;
unresolved unnamed entities retain their MID. Types are taken from the
schema, not synthesized from neighboring facts. The native IDs, graph
topology, split assignments and reference trajectories do not change.

The final `Multi-Paths-Label` is regenerated using the new node and relation titles for
every reference triple; `Source` and `Answer` are synchronized as well. Both
`Multi-Paths` and `Multi-Paths-Label` wrap the existing paths in a single outer
group to match MQuAKE-ST; intermediate-stage and audit columns keep their original names.
The script checks every reference edge against the benchmark graph, validates
traversal and answer endpoints, and regenerates all hop and answer-type
subsets.

# Native and directional seed extraction

[Home](../README.md) · [Documentation index](README.md)

```bash
python -u code/02a_extract_seeds.py --qa output/qa_temp/cwq_qa_nhop.csv \
    --logs logs --validate-only

python -u code/02a_extract_seeds.py --qa output/qa_temp/cwq_qa_nhop.csv \
    --freebase "freebase/data/*.parquet" --output output/seeds --logs logs \
    --threads 16 --memory 16GB --names

python -u code/02b_extract_directional_seeds.py \
    --qa output/qa_temp/cwq_qa_nhop.csv --seeds output/seeds \
    --output output/seeds_directional --logs logs
```

Stage 02a enumerates all complete, query-consistent entity trajectories
against the original snapshot, with native triple directions and any
supported inequality enforced. This is not shortest-path search. The
language filter is satisfied by entity URI answers. It distinguishes
released, graph-additional, graph-derived and missing released answers.
Test endpoints are graph-derived, not official withheld annotations.

Stage 02b projects reference paths to directed actions
`(current_entity, relation, direction, next_entity)` and unique observed
directional contexts `(current_entity, relation, direction)`. Native triples
remain unchanged. An edge observed in both directions may have two directed
actions. The outputs include reference JSONL, native seed triples, coverage
and answer provenance, directional seed triples and pairs, and their
fingerprints.

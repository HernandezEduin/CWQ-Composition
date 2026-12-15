# Graph expansion and directional hybrid pruning

[Home](../README.md) · [Documentation index](README.md)

```bash
python -u code/03a_expand_graph.py \
    --freebase "freebase/data/*.parquet" --qa output/qa_temp/cwq_qa_nhop.csv \
    --seeds output/seeds --output output/expanded --logs logs --hops 3 \
    --threads 16 --memory 16GB

python -u code/03b_directional_prune.py \
    --expanded output/expanded --seeds output/seeds --directed-seeds output/seeds_directional \
    --policy hybrid --depths 3 --thresholds 80 \
    --output output/graph_directional_selected --logs logs/directional_selected \
    --threads 16 --memory 16GB --export-all
```

The expansion is multi-source bidirectional BFS from all seed nodes, using
only relation predicates appearing in eligible QA queries. It collects
incident native MID-to-MID edges to depth 3; it is not induced-subgraph
closure. Each distinct triple receives its earliest expansion depth.

For frequency pruning, count each endpoint occurrence in the deduplicated
expanded graph (a self-loop contributes twice). Keep a triple when both
endpoints are seed entities or have frequency strictly greater than 80
(each endpoint is evaluated independently). Seed entities are exempt.
Frequencies are calculated before pruning, not iteratively.

Directional protection retains every edge matching an observed reference
context: for `->`, keep edges with the same head and predicate; for `<-`,
keep edges with the same tail and predicate. The final graph is the union
of this protected neighborhood and the frequency-only graph. Protection is
triple-only and nonrecursive. No new relation vocabulary is introduced.

The legacy scripts `03_build_graph.py` and `03b_prune_graph.py` are included
for alternative graph construction experiments. They are not invoked by
the selected runner. The directional script also supports other policies,
depths and thresholds; use separate output directories for ablations.

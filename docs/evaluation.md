# Evaluation scope and limitations

[Home](../README.md) · [Documentation index](README.md)

- The KG is **benchmark-conditioned**, not a full or answer-independent
  Freebase snapshot. Seed extraction uses the released SPARQL from all splits,
  including test. This is appropriate for controlled navigation over a fixed
  graph, but must be disclosed and must not be presented as inductive
  construction from training data alone.
- Test answers are independently reconstructed from released queries, not
  recovered official hidden annotations. The natural-language question may
  not align perfectly with the original machine-generated SPARQL.
- Use native bidirectional traversal if evaluating the reconstructed paths;
  do not treat the native edge orientation as the traversal direction.
  Candidate action truncation and no-op behavior are downstream evaluation
  choices, not graph-construction operations.
- During inference, expose only the natural-language question, topic and
  allowed graph observations; do not supply gold `Direction`, `Rel-Key`,
  `Multi-Paths`, `Multi-Paths-Label`, answers or SPARQL. If the protocol supplies hop count,
  disclose that choice.
- Typed CVT labels expose schema-level information, not a description of
  adjacent facts. Retain the pre-enrichment node table for controlled
  comparisons of observation representations.
- Exact train/test text deduplication does not guarantee semantic or
  template-level separation. Train/dev duplicates, cycles, topic-as-answer
  cases and training-only one-hop instances are retained and logged.
- Official test answers and semantic completeness are not established by
  query consistency alone.

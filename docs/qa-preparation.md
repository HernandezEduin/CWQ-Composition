# QA preparation

[Home](../README.md) · [Documentation index](README.md)

```bash
python -u code/01_prepare_qa.py --source source --output output/qa_temp --logs logs
```

Select the original `composition` category and parse only a supported,
single-topic linear SPARQL chain terminating at `?x`. All hop lengths supported
by this grammar are admitted; the reference run contains 1–5 hops.
Train/dev answers must be entity IDs (`m.*` or `g.*`); official test answers are
not present. Unsupported operators, branches, ordering, aggregation and other
unsupported query syntax are excluded with explicit reasons. The parser is
not a general-purpose SPARQL interpreter.

`Direction` (`->` or `<-`) and `Rel-Key` are parallel JSON arrays in traversal
order. `Hops` counts native triples, including CVT traversal. The original
query and question IDs are preserved. Optional `--rog` support exists for
temporary display hints but is **not** used in this reconstruction.

The standard inequality `FILTER (?x != ?c)` applies only if present, and
uses the actual variable position. It is not a prohibition on all cycles.
The standard answer-language filter admits URI-valued answers regardless of
their label language; entity-only extraction excludes literal answers.

## Source identifiers and annotations

`Reference-ID` is copied from CWQ `ID`; `WebQSP-ID` records the original `webqsp_ID` only as provenance. Neither shared WebQSP IDs nor original source question text imply a paraphrase family. No family-size or cross-split family constraint is imposed. The original split and unique example ID are preserved. The original `question` and `machine_question` are distinct fields, and the latter is the basis of the released SPARQL. See [dataset format](dataset-format.md).

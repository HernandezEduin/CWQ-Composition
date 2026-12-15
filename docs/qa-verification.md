# QA verification and organization

[Home](../README.md) · [Documentation index](README.md)

```bash
python -u code/04a_verify_qa.py \
    --qa output/qa_temp/cwq_qa_nhop.csv --seeds output/seeds \
    --graph output/kg_pre_cvt \
    --output output/qa_verified --logs logs

python -u code/04b_organize_qa.py \
    --qa output/qa_verified/cwq_qa_nhop.csv \
    --output output/qa_clean --logs logs/qa_clean
```

Stage 04a verifies reference paths, native edge orientation, annotated
constraints, seed coverage and file hashes. It excludes questions without
complete graph evidence or with any released answer lacking evidence.
All verified endpoints are retained; graph-additional endpoints are
distinguished from original released answers in provenance logs. Original
question numbers, original CWQ identifiers and splits are preserved.

Stage 04b removes exact test question text that also appears in train,
retaining all training instances. It does not remove train–dev duplicates
or within-split duplicates. These are logged. Topic-as-answer cases, cyclic
paths, immediate backtracking and one-hop questions are retained and flagged.
Original SPARQL, the machine-generated question, WebQSP source ID and other construction annotations
are moved to the supplementary table, joined by `Reference-ID`.

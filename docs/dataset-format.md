# Final dataset format

[Home](../README.md) · [Documentation index](README.md)

The default final directories are:

```text
output/link_prediction_directional_typed_v2/
├── triplets.txt
├── node_data.csv
├── relation_data.csv
├── node_types.csv
└── statistics.json

output/qa_final_typed_v2/
├── cwq_qa_nhop.csv
├── cwq_qa_1hop.csv
├── cwq_qa_2hop.csv
├── cwq_qa_3hop.csv
├── cwq_qa_4hop.csv
├── cwq_qa_5hop.csv
├── cwq_qa_sa_nhop.csv
├── cwq_qa_ma_nhop.csv
├── cwq_qa_supplementary.csv
└── cwq_question_families.csv
```

The KG and QA are separate. `triplets.txt` is headerless, tab-separated
native `(head, relation, tail)` triples. `node_data.csv` has `MID,Title,Alias`;
`relation_data.csv` has `RID,Title`. `node_types.csv` records `MID,Is-CVT,
Type-Status,Types,CVT-Types`. Type lists and QA list-valued cells are JSON;
aliases in the node table use `|`.

### Primary QA schema

| Column | Description |
|---|---|
| `Question-Number` | Stable construction ID; may have gaps |
| `Reference-ID` | Original CWQ example ID; supplementary join key |
| `Question` | Natural-language question |
| `Question-Family-ID` | Original WebQuestionsSP family ID |
| `Question-Family-Size` | Number of retained instances in that family |
| `Source`, `Source-Entity` | Canonical topic title and MID |
| `Answer`, `Answer-Entity` | Parallel JSON arrays of canonical answer titles and MIDs |
| `Direction` | JSON list of forward/backward traversal directions |
| `Rel-Key` | JSON list of relation IDs in traversal order |
| `Hops` | Number of native edges in the reference query |
| `SplitLabel` | `train`, `dev` or `test` |
| `Path` | JSON list of all reference paths, each an ordered list of native triples |
| `Paths-Label` | Same nested structure as `Path`, using canonical labels |
| `Path-Count` | Number of distinct reference trajectories |
| `Answer-Count` | Number of distinct verified answers |

There are 17 primary columns. In both path fields, each triple retains native
head/relation/tail orientation, even for a backwards traversal. `Direction`
determines how the triples are traversed. Labels are for display; MIDs are
authoritative for identity and evaluation.

The supplementary table retains `Reference-ID`, `Question-Paraphrased`,
`Question-Machine`, `SPARQL`, `Answer-Annotations`, `WebQSP-Question`,
`Composition-Answer`, `Composition-Type` and `Released-Answer-Entity`.
The pre-enrichment `Path-Label` is archived in the local enrichment logs
rather than retained as a duplicate supplementary column.

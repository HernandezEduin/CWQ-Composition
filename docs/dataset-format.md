# Final dataset format

[Home](../README.md) · [Documentation index](README.md)

The default final directories are:

```text
output/kg/
├── triplets.txt
├── node_data.csv
├── relation_data.csv
├── node_types.csv
└── statistics.json

output/qa/
├── cwq_qa_nhop.csv
├── cwq_qa_1hop.csv
├── cwq_qa_2hop.csv
├── cwq_qa_3hop.csv
├── cwq_qa_4hop.csv
├── cwq_qa_5hop.csv
├── cwq_qa_sa_nhop.csv
├── cwq_qa_ma_nhop.csv
├── cwq_qa_supplementary.csv
└── parquet/                   # Optional Stage 04c
    ├── train.parquet
    ├── dev.parquet
    └── test.parquet
```

The KG and QA are separate. `triplets.txt` is headerless, tab-separated
native `(head, relation, tail)` triples. `node_data.csv` has `MID,Title,Alias`;
`relation_data.csv` has `RID,Title`. `node_types.csv` records `MID,Is-CVT,
Type-Status,Types,CVT-Types`. Type lists and QA list-valued cells are JSON;
aliases in the node table use `|`. Generated CVT titles are type-only display
labels (e.g., `CVT (Performance)`) and need not be unique. Native MIDs remain
the authoritative entity identifiers.

### Primary QA schema

| Column | Description |
|---|---|
| `Question-Number` | Stable construction ID; may have gaps |
| `Reference-ID` | Original CWQ example ID; supplementary join key |
| `Question` | Natural-language question |
| `Source`, `Source-Entity` | Canonical topic title and MID |
| `Answer`, `Answer-Entity` | Parallel JSON arrays of canonical answer titles and MIDs |
| `Direction` | JSON list of forward/backward traversal directions |
| `Rel-Key` | JSON list of relation IDs in traversal order |
| `Hops` | Number of native edges in the reference query |
| `SplitLabel` | `train`, `dev` or `test` |
| `Multi-Paths` | Four-level JSON list: group → path → hop → triple components |
| `Multi-Paths-Label` | Same structure as `Multi-Paths`, using canonical labels |
| `Path-Count` | Number of distinct reference trajectories |
| `Answer-Count` | Number of distinct verified answers |

There are 15 primary columns. Each QA row stores a single outer group containing all reference trajectories, matching MQuAKE-ST. `Path-Count` counts the paths inside that group, not the group itself. In both path fields, each triple retains native
head/relation/tail orientation, even for a backwards traversal. `Direction`
determines how the triples are traversed. Labels are for display; MIDs are
authoritative for identity and evaluation.

The supplementary table retains `Reference-ID`, `Question-Machine`, `SPARQL`,
`Answer-Annotations`, `WebQSP-ID`, `Composition-Answer`, `Composition-Type`
and `Released-Answer-Entity`.

`Reference-ID` maps to the unique original CWQ `ID`. `WebQSP-ID` maps to
`webqsp_ID`, the original WebQuestionsSP example from which CWQ was constructed;
it is provenance only, not a grouping of paraphrases. No question-family
identifier, family size, redundant paraphrase field or WebQSP question text is
exported. `Question` is the original natural-language CWQ `question`;
`Question-Machine` is the original `machine_question` before paraphrasing.
`SPARQL` was constructed for the machine question and may differ semantically
from the human paraphrase. `Composition-Type` is the source's estimated
`compositionality_type`, not a manually verified semantic classification.
`Answer-Annotations` preserves the released `answers` list; test annotations
are withheld. `Released-Answer-Entity` distinguishes released answer IDs from
reconstructed endpoints. `Composition-Answer` is optional source metadata
and may be empty.
The pre-enrichment `Paths-Label` is archived in the local enrichment logs
rather than retained as a duplicate supplementary column.

## Optional Parquet export

See [Stage 04c](parquet-export.md) for the split files and native nested column types. The primary CSV and supplementary table remain unchanged.

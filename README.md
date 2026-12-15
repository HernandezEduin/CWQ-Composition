# CWQ-Composition: Reproducible KG and QA reconstruction

CWQ-Composition is an entity-navigation reconstruction of **ComplexWebQuestions v1.1**
(CWQ) using the Freebase RDF snapshot distributed as Parquet by CleverThis.
It retains linear composition queries, reconstructs their entity-valued
reference trajectories, builds a separate directional-hybrid knowledge graph
(KG), and produces question-answer (QA) files with human-readable path labels.

This repository distributes **reconstruction code**, not the upstream CWQ
question files, Freebase dump, or generated dataset. No RoG, web snippets,
MID-to-name converter, previous extraction, or externally supplied seed graph
is required. The selected configuration reproduces our December 2026 build.

## 1. Prerequisites and source layout

- Linux or another Bash-compatible environment; Python 3.10 or later.
- DuckDB **2.0.1**, the version recorded in the successful reference run.
- Reference execution settings: 16 DuckDB threads and a 16 GB DuckDB memory
  limit. This is not a bound on total process memory. Allow substantial disk
  space for intermediate DuckDB databases, Parquet exports and spill files
  beyond the approximately 32.48 GB input dump. No GPU is required.
- Obtain the two upstream datasets independently and comply with their terms.

Extract the inputs into the repository root:

```text
cwq_composition/
├── code/
│   ├── cwq_common.py
│   ├── 01_prepare_qa.py
│   ├── 02a_extract_seeds.py
│   ├── 02b_extract_directional_seeds.py
│   ├── 03a_expand_graph.py
│   ├── 03b_directional_prune.py
│   ├── 03c_graph_metadata.py
│   ├── 03d_enrich_cvt.py
│   ├── 04a_finalize_qa.py
│   ├── 04b_organize_qa.py
│   └── test_*.py
├── scripts/
│   ├── download_data.sh
│   └── reconstruct.sh
├── source/
│   ├── ComplexWebQuestions_train.json
│   ├── ComplexWebQuestions_dev.json
│   └── ComplexWebQuestions_test.json
├── freebase/
│   └── data/
│       └── *.parquet
├── output/               # Created by reconstruction (ignored)
├── logs/                 # Created by reconstruction (ignored)
├── requirements.txt
└── README.md
```

The singular `ComplexWebQuestion_*.json` spelling is also supported; provide
exactly one file for each split. Test answer annotations must be withheld, as
in the original CWQ release.

Freebase input: [CleverThis/freebase](https://huggingface.co/datasets/CleverThis/freebase).
The reference snapshot contained 964 Parquet files (32,476,432,840 bytes in total).
The RDF columns are `subject`, `predicate`, `object`, `object_type`,
`object_datatype` and `object_language`. RDF resources use the namespace
`http://rdf.freebase.com/ns/`; the scripts expect `uri` and `literal` object
types. If the shards are directly inside `freebase/`, override the glob as
shown below.

CWQ source: [ComplexWebQuestions](https://www.tau-nlp.sites.tau.ac.il/compwebq),
version 1.1, released 2018-06-29. Use the original question JSON files, not a
third-party preprocessed dataset. The reference files had the following SHA-256
fingerprints:

| Split | SHA-256 |
|---|---|
| Train | `5d88a0b20afadcff10b275113074068b086871fa6698a68022d2dc40ce75d10e` |
| Dev | `9f57bb8744b8a646b2c16cf555e72b75e70b334b3dba7205e78baf69658f741d` |
| Test | `273b65df352d65729609b9009eb8bd5ab3da312578129c20d782d07befb14404` |

The source manifest records Parquet file paths and sizes, not content hashes.
For a publication-quality reproduction, record the upstream snapshot revision
and/or compute SHA-256 hashes of all shards separately. Different local
absolute paths may change manifest hashes even for identical source content.

## 2. Quick start

From the repository root, install the dependencies. If the inputs have not yet been downloaded, use the optional downloader:

```bash
python -m pip install -r requirements.txt

# Optional: acquire upstream inputs independently.
# python -m pip install -U huggingface_hub
# bash ./scripts/download_data.sh
# CWQ_ZIP=/path/to/ComplexWebQuestions_V1_1.zip bash ./scripts/download_data.sh cwq

# Lightweight local regression tests (no full RDF dump required).
python code/test_core.py
python code/test_stage3d.py

# Run the full selected construction.
bash ./scripts/reconstruct.sh
```

The runner does not download anything, install dependencies automatically,
modify source files, or delete previous results. Run from a fresh checkout
with empty or absent `output/` and `logs/` directories. Each stage stops on error.
The Bash entry points resolve the repository root automatically; run individual
Python commands from that root. All intermediate and final construction artifacts
are under `output/`; audit logs remain in the top-level `logs/` directory.
If an execution fails, retain its logs for diagnosis and rerun the failed stage
manually after moving its partial output aside, or reproduce in a fresh checkout.
For an existing checkout with older root-level outputs, keep or archive those
artifacts locally. The runner does not migrate them automatically. Move any
existing `logs/` directory aside before a full fresh run.

Optional execution settings:

```bash
THREADS=8 MEMORY=8GB bash ./scripts/reconstruct.sh

# If the Parquet files are directly under ./freebase:
FREEBASE_GLOB="freebase/*.parquet" bash ./scripts/reconstruct.sh
```

The default executable is `python`; set `PYTHON=python3` or an absolute
interpreter path if necessary. `FREEBASE_GLOB` must remain a single quoted glob.
The DuckDB pin reflects the recorded environment; if unavailable for your
platform, install a compatible version explicitly and verify all reference
checks rather than assuming byte-identical results.

## 3. Pipeline and selected configuration

| Execution order | Script | Output |
|---|---|---|
| 1 | `code/01_prepare_qa.py` | `output/qa_temp/` |
| 2 | `code/02a_extract_seeds.py` | `output/seeds/` |
| 3 | `code/02b_extract_directional_seeds.py` | `output/seeds_directional/` |
| 4 | `code/03a_expand_graph.py` | `output/expanded/` |
| 5 | `code/03b_directional_prune.py` | `output/graph_directional_selected/h3_t80/` |
| 6 | `code/03c_graph_metadata.py` | `output/link_prediction_directional/` |
| 7 | `code/04a_finalize_qa.py` | `output/qa_final_directional/` |
| 8 | `code/04b_organize_qa.py` | `output/qa_final_clean/` |
| 9 | `code/03d_enrich_cvt.py` | `output/link_prediction_directional_typed_v2/`, `output/qa_final_typed_v2/` |

Stage 03d runs **after** 04b because it synchronizes metadata with cleaned QA.
The selected graph is the union of the depth-3 frequency-pruned graph
(threshold 80) and the observed directional seed-relation neighborhoods.
No action cap, random sampling, synthetic inverse triples or CVT collapse is
used in construction.

### 3.1. Temporary QA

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

### 3.2. Native and directional reference seeds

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

### 3.3. Graph expansion and directional hybrid pruning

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

### 3.4. Multilingual canonical metadata

```bash
python -u code/03c_graph_metadata.py \
    --freebase "freebase/data/*.parquet" \
    --variant output/graph_directional_selected/h3_t80 \
    --seeds output/seeds --initial-nodes output/qa_temp/node_data.csv \
    --output output/link_prediction_directional --logs logs \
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

### 3.5. QA finalization and organization

```bash
python -u code/04a_finalize_qa.py \
    --qa output/qa_temp/cwq_qa_nhop.csv --seeds output/seeds \
    --graph output/link_prediction_directional \
    --output output/qa_final_directional --logs logs

python -u code/04b_organize_qa.py \
    --qa output/qa_final_directional/cwq_qa_nhop.csv \
    --output output/qa_final_clean --logs logs/qa_final_clean
```

Stage 04a verifies reference paths, native edge orientation, annotated
constraints, seed coverage and file hashes. It excludes questions without
complete graph evidence or with any released answer lacking evidence.
All verified endpoints are retained; graph-additional endpoints are
distinguished from original released answers in provenance logs. Original
question numbers and splits are preserved, and retained family sizes are
recomputed.

Stage 04b removes exact test question text that also appears in train,
retaining all training instances. It does not remove train–dev duplicates
or within-split duplicates. These are logged. Topic-as-answer cases, cyclic
paths, immediate backtracking and one-hop questions are retained and flagged.
`Question-Paraphrased`, original SPARQL and other construction annotations
are moved to the supplementary table, joined by `Reference-ID`.

### 3.6. Type-aware CVT metadata and path labels

```bash
python -u code/03d_enrich_cvt.py \
    --freebase "freebase/data/*.parquet" \
    --manifest logs/02_freebase_manifest.json \
    --graph output/link_prediction_directional --qa-dir output/qa_final_clean --seeds output/seeds \
    --output-graph output/link_prediction_directional_typed_v2 \
    --output-qa output/qa_final_typed_v2 --logs logs/cvt_enrichment \
    --threads 16 --memory 16GB
```

Compound Value Types (CVTs) are identified by explicit mediator declarations
(`freebase.type_hints.mediator`) and type membership (`type.object.type`).
The corrected extractor resolves type MIDs and schema IDs through
`type.object.id` before matching. An unnamed node is not assumed to be a CVT.
Zero resolved CVT matches cause an error rather than a silent no-op.

Unnamed confirmed CVTs receive labels of the form
`CVT (Government Position Held) - <MID>`; multiple confirmed mediator types
are listed deterministically. Existing official names remain unchanged;
unresolved unnamed entities retain their MID. Types are taken from the
schema, not synthesized from neighboring facts. The native IDs, graph
topology, split assignments and reference trajectories do not change.

`Paths-Label` is regenerated using the new node and relation titles for
every reference triple; `Source` and `Answer` are synchronized as well.
The script checks every reference edge against the final graph, validates
traversal and answer endpoints, and regenerates all hop and answer-type
subsets.

## 4. Final artifacts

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

## 5. Reference-run statistics

These are observed results from the December 2026 build, not hard-coded
filtering targets. The runner compares selected final metrics and the native
triple SHA-256 against the reference run and reports discrepancies.

| Metric | Reference value |
|---|---:|
| Temporary QA | 12,037 |
| QA after evidence filtering | 12,033 |
| QA after train/test exact deduplication | 12,032 |
| Question families | 2,064 |
| QA–answer pairs | 41,399 |
| Retained reference paths | 63,588 |
| Native seed triples (before final deduplication) | 19,881 |
| Seed entities | 15,742 |
| Observed directional seed contexts | 12,744 |
| Expanded triples at depth 3 | 138,953,050 |
| Frequency-only triples (depth 3, threshold 80) | 669,848 |
| Protected neighborhood triples | 23,735 |
| Restored triples | 3,733 |
| Final KG triples | 673,581 |
| Final KG entities | 104,638 |
| Final KG relations | 450 |
| Mean native out-degree | 6.437 |
| Weakly connected components | 9 |
| Largest weak component | 104,615 entities |
| Confirmed mediator-type members | 10,340 |
| Generated type-aware CVT titles | 9,354 |
| Remaining unnamed entities | 17 |

| Hops | Train | Dev | Test | Total |
|---:|---:|---:|---:|---:|
| 1 | 7 | 0 | 0 | 7 |
| 2 | 5,706 | 603 | 659 | 6,968 |
| 3 | 3,242 | 446 | 396 | 4,084 |
| 4 | 786 | 66 | 116 | 968 |
| 5 | 5 | 0 | 0 | 5 |
| Total | 9,746 | 1,115 | 1,171 | 12,032 |

The final KG triplet file SHA-256 in the reference run was
`f6345b1fef2f36fd9e078d49149aca6a98271fcc528d9094c3c363ddc34a2057`.

## 6. Evaluation scope and limitations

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
  `Path`, `Paths-Label`, answers or SPARQL. If the protocol supplies hop count,
  disclose that choice.
- Typed CVT labels expose schema-level information, not a description of
  adjacent facts. Retain the pre-enrichment node table for controlled
  comparisons of observation representations.
- Exact train/test text deduplication does not guarantee semantic or
  template-level separation. Train/dev duplicates, cycles, topic-as-answer
  cases and training-only one-hop instances are retained and logged.
- Official test answers and semantic completeness are not established by
  query consistency alone.

## 7. Logs and verification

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

## 8. Licensing, redistribution and attribution

This repository is a code-only release. Upstream data and derived outputs
are excluded from Git tracking by default. The original CWQ v1.1 README
mentions GPL v2+ for software, references a missing license file, and does
not unambiguously grant redistribution rights for question data. Obtain
clarification from the rights holders before publicly redistributing the
CWQ-derived QA, original SPARQL, or reconstructed test annotations. Local
reconstruction does not itself grant a downstream redistribution license.

The Freebase data dump is distributed under
[CC BY 2.5](https://creativecommons.org/licenses/by/2.5/); see
[Google's Freebase data dumps documentation](https://developers.google.com/freebase)
and the [Parquet conversion dataset card](https://huggingface.co/datasets/CleverThis/freebase).
Attribute the upstream sources and disclose the modifications (seed-based
selection, expansion, pruning, multilingual titles and generated CVT labels).
Check any CWQ-derived aliases or other inherited metadata before releasing
the KG separately.

The code license is separate from upstream data licenses. A license for
the reconstruction code should be selected and added by its rights holders
before publishing; this README does not grant a license on their behalf.

Do not commit `source/`, `freebase/`, `output/`, `logs/`, generated QA/KG, scratch files, or
detailed audit logs to the public code repository. Some logs contain
original questions, SPARQL, answer annotations and generated paths.
The included `.gitignore` covers the default pipeline locations, but review
`git status` before every release.

## 9. References

Please cite the original CWQ paper and attribute Freebase and its Parquet
conversion when using the reconstruction.

- Alon Talmor and Jonathan Berant. 2018. *The Web as a Knowledge-base for
  Answering Complex Questions.* NAACL-HLT.
  https://aclanthology.org/N18-1059/
- ComplexWebQuestions v1.1, 2018-06-29.
  https://www.tau-nlp.sites.tau.ac.il/compwebq
- Freebase RDF data dumps. https://developers.google.com/freebase
- CleverThis/freebase. https://huggingface.co/datasets/CleverThis/freebase

Add the reconstruction's own citation and repository URL when available.

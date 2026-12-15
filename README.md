# CWQ-Composition

A reproducible reconstruction of [ComplexWebQuestions v1.1](https://www.tau-nlp.sites.tau.ac.il/compwebq) for multi-hop knowledge graph navigation, using the [Freebase Parquet snapshot](https://huggingface.co/datasets/CleverThis/freebase). CWQ-Composition reconstructs entity-valued reference paths, builds a directional-hybrid KG, and provides multilingual entity titles and type-aware CVT labels.

CWQ-Composition is a navigation-ready benchmark developed in the context of the [THESEUS framework](https://github.com/HalcyonSolutions/THESEUS), supporting evaluation of both answer correctness and path fidelity.

This is a **code-only repository**. The original data and reconstructed artifacts are obtained or generated locally.

## Quick start

Requires Linux or a Bash-compatible environment, Python 3.10+, and `curl` for downloading the CWQ ZIP. Allow substantial disk space beyond the approximately 32.5 GB Freebase input. No GPU is required.

```bash
python -m pip install -r requirements.txt
bash ./scripts/download_data.sh
bash ./scripts/reconstruct.sh
```

If the inputs are already downloaded, skip the download step. Place the original CWQ v1.1 JSON files in `source/` and Freebase Parquet shards in `freebase/data/`. The downloader uses the original CWQ v1.1 Dropbox ZIP and extracts the three question files and the original `README.txt`. A downloaded ZIP is retained under `source/` for reuse. If you already have the ZIP, use:

```bash
CWQ_ZIP=/path/to/CWQ_V1_1.zip bash ./scripts/download_data.sh cwq
```

The runner uses 16 threads, a 16 GB DuckDB memory limit, expansion depth 3 and frequency threshold 80 by default. It refuses to overwrite nonempty `output/` or `logs/` directories. See the [setup guide](docs/setup.md) for additional options and regression tests.

## Repository layout

```text
CWQ-Composition/
├── code/       # Python reconstruction stages and tests
├── scripts/    # Download and reconstruction entry points
├── docs/       # Detailed documentation
├── source/     # Original CWQ JSON (local)
├── freebase/   # Freebase Parquet files (local)
├── output/     # Generated QA, KG and intermediate files (local)
├── logs/       # Construction and verification logs (local)
├── LICENSE
└── requirements.txt
```

## Benchmark outputs

| Component | Location |
|---|---|
| KG | `output/kg/` |
| QA | `output/qa/` |
| QA Parquet (optional) | `output/qa/parquet/` |
| Pre-CVT metadata control | `output/kg_pre_cvt/` |
| Verification | `logs/reconstruction_reference_check.json` |

The December 2026 reference build contains **104,638 entities, 450 relations, 673,581 triples and 12,032 QA instances** (9,746 train / 1,115 dev / 1,171 test), with 63,588 reference paths. See [dataset format](docs/dataset-format.md) and [reference statistics](docs/statistics.md).

Optional: run `python code/04c_export_parquet.py` after reconstruction to export train, dev and test Parquet files, or use `bash ./scripts/reconstruct.sh --parquet` for a fresh run. See [Parquet export](docs/parquet-export.md).

## Documentation

- [Setup and data acquisition](docs/setup.md)
- [Reconstruction pipeline and stage commands](docs/pipeline.md)
- [Dataset files and schema](docs/dataset-format.md)
- [Evaluation scope and limitations](docs/evaluation.md)
- [Statistics and reproducibility](docs/statistics.md) · [Verification and logs](docs/verification.md)
- [Full documentation index](docs/README.md)

## Evaluation and licensing

The KG is benchmark-conditioned using released queries from all splits. Test answers are reconstructed from Freebase, not the official withheld answers. `Reference-ID` preserves the unique CWQ example ID; WebQuestionsSP IDs are supplementary provenance, not paraphrase-family identifiers. Reference trajectories and SPARQL are evaluation annotations, not inference inputs.

Freebase is distributed under [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/). CWQ's original notice does not unambiguously license redistribution of its question data; seek clarification before publishing derived QA. The reconstruction code and its original documentation are licensed under the [MIT License](LICENSE), which does not extend to upstream data or grant redistribution rights to derived datasets. See [licensing and attribution](docs/licensing.md).

## Citation

If you use CWQ-Composition, its reconstruction pipeline, or the reconstructed benchmark in your research, please cite our work, [*Theseus in the Graph: Towards Traceable Multi-Hop Graph Navigation*](https://arxiv.org/abs/2609.14528):

```bibtex
@article{hernandez2026theseus,
  author  = {Hernandez, Eduin E. and Garcia, Luis F. and Askar, Nurassyl and Diaz, Sergio A. and Rini, Stefano},
  title   = {Theseus in the Graph: Towards Traceable Multi-Hop Graph Navigation},
  journal = {arXiv preprint arXiv:2609.14528},
  year    = {2026}
}
```

Please also cite Alon Talmor and Jonathan Berant (2018), [The Web as a Knowledge-base for Answering Complex Questions](https://aclanthology.org/N18-1059/), and attribute Freebase and CleverThis. See the [THESEUS project](https://github.com/HalcyonSolutions/THESEUS) for related navigation-ready benchmarks and evaluation resources.

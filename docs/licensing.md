# Licensing, redistribution and attribution

[Home](../README.md) · [Documentation index](README.md)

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

The original CWQ-Composition reconstruction code and its associated original
documentation are licensed under the [MIT License](../LICENSE), copyright
(c) 2026 CWQ-Composition contributors. This license is separate from upstream
data licenses. It does not cover ComplexWebQuestions or Freebase data or grant
redistribution rights to derived QA or KG artifacts. Those remain subject to
the applicable upstream terms and any additional rights or permissions.

Do not commit `source/`, `freebase/`, `output/`, `logs/`, generated QA/KG, scratch files, or
detailed audit logs to the public code repository. Some logs contain
original questions, SPARQL, answer annotations and generated paths.
The included `.gitignore` covers the default pipeline locations, but review
`git status` before every release.

## References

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

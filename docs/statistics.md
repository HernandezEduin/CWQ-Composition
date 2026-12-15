# Reference-run statistics

[Home](../README.md) · [Documentation index](README.md)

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

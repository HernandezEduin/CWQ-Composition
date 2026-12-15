#!/usr/bin/env python3
"""Compare reconstruction summary with the recorded reference build."""
import json
from pathlib import Path
actual = json.loads(Path("logs/cvt_enrichment/03d_summary.json").read_text())
expected = {"nodes":104638,"relations":450,"triples":673581,"qa_count":12032,
            "reference_paths":63588,"qa_answer_pairs":41399,"cvt_type_members":10340,
            "titles_changed":9354,"unnamed_after":17,
            "by_split":{"train":9746,"dev":1115,"test":1171},
            "triplets_sha256":"f6345b1fef2f36fd9e078d49149aca6a98271fcc528d9094c3c363ddc34a2057"}
mismatches = []
for key, value in expected.items():
    observed = actual.get(key)
    print(f"{key}: {observed} (reference: {value})")
    if observed != value:
        mismatches.append(key)
if mismatches:
    print("WARNING: reference-run differences:", ", ".join(mismatches))
    print("Inspect source manifests and audit logs before claiming exact reproduction.")
else:
    print("All selected reference-run checks match.")
Path("logs/reconstruction_reference_check.json").write_text(
    json.dumps({"expected":expected,"observed":{k:actual.get(k) for k in expected},
                "mismatches":mismatches},indent=2)+"\n")

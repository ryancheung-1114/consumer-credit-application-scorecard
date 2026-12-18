"""Cross-check standalone JS against the original Python scorer. Requires Node 18+."""
import csv
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from src.score import score_applications

model = json.loads((ROOT / "models/scorecard_spec.json").read_text(encoding="utf-8"))
with (ROOT / "data/synthetic_applications.csv").open(encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))
base = rows[0]
for field, rule in model["binning_rules"].items():
    values = [None, ""]
    if rule["type"] == "category":
        values += list(rule["mapping"]) + ["unseen", " CREDIT_CARD "]
    else:
        values += [-1, 0, 1, "invalid"]
        delta = 1 if rule.get("whole_number") else 0.01
        for cut in rule["cuts"]:
            values += [cut - delta, cut, cut + delta]
        if rule.get("whole_number"):
            values.append(1.5)
    for val in values:
        for term in (36, 60):
            rows.append({**base, field: val, "term_months": term})

expected = score_applications(pd.DataFrame(rows, dtype="string"), model)
result = subprocess.run(
    ["node", str(HERE / "check.cjs"), "--score"], input=json.dumps(rows),
    capture_output=True, check=True, text=True,
)
actual = pd.DataFrame(json.loads(result.stdout))[expected.columns]
pd.testing.assert_frame_equal(expected, actual, check_dtype=False, atol=1e-9, rtol=1e-12)
print(f"PASS • {len(rows)} rows, including both terms and all trained boundaries")

"""Staff-only scenario replay. No live policy writes, overrides or applicant persistence."""
import csv
import io
import json
import math
import re
from itertools import product

import pandas as pd

from lending import CHAMPION, MODEL, VERSION, decide, model_inputs, score_applications, validate_terms

# Display label, minimum, maximum. Percentages are whole percentage points.
FIELDS = {
    "min_income": ("Minimum annual income ($)", 0, 1000000),
    "inq_from": ("Refer from enquiry count", 1, 100),
    "util_over_pct": ("Refer above utilisation (%)", 0, 300),
    "min_score": ("Minimum points · 0 disables", 0, 1000),
    "dsr_pct": ("Peak DSR cap (%)", 10, 80),
    "min_raroc_pct": ("Loan RAROC floor (%)", 0, 100),
    **{f"{g}_max_pct": (f"Grade {g.upper()} · max Bad (%)", 1, 99) for g in "abcd"},
    **{f"{g}_rate_pct": (f"Grade {g.upper()} · annual rate (%)", 1, 40) for g in "abc"},
}
LIMIT_FIELDS = {
    "watch_bad": ("Watch P(Bad) (%)", 0, 99),
    "stop_bad": ("Stop P(Bad) (%)", 1, 100),
    "max_loss": ("Loss budget ($)", 0, 1000000000),
    "min_offer": ("Minimum offer share (%)", 0, 100),
    "min_return": ("Portfolio RAROC floor (%)", 0, 100),
}
LIMITS = dict(watch_bad=12, stop_bad=16, max_loss=1000000, min_offer=25, min_return=12)
ACTIONS = ["Declined", "Manual review"]
COLUMNS = ("id", "amount", "term", "purpose", "income", "debt", "housing", "util", "inq", "bankrupt")


def validate(rules, limits):
    for data, schema, expected in [(rules, FIELDS, CHAMPION), (limits, LIMIT_FIELDS, LIMITS)]:
        if type(data) is not dict or data.keys() != expected.keys():
            raise ValueError("Unexpected or missing settings.")
        for key, (label, low, high) in schema.items():
            if type(data[key]) is not int or not low <= data[key] <= high:
                raise ValueError(f"{label} requires an integer from {low} to {high}.")
    if rules["bankruptcy"] not in ACTIONS:
        raise ValueError("Bankruptcy requires a decline or manual review.")
    if not rules["a_max_pct"] < rules["b_max_pct"] < rules["c_max_pct"] < rules["d_max_pct"]:
        raise ValueError("Bad ceilings must increase strictly from A to D.")
    if not rules["a_rate_pct"] <= rules["b_rate_pct"] <= rules["c_rate_pct"]:
        raise ValueError("Annual rates must be non-decreasing from A to C.")
    if limits["watch_bad"] >= limits["stop_bad"]:
        raise ValueError("The watch threshold must be lower than the stop threshold.")


def export_policy(rules, limits):
    validate(rules, limits)
    return json.dumps(dict(baseline=VERSION, rules=rules, limits=limits), indent=2)


def read_policy(raw):
    if len(raw) > 16384:
        raise ValueError("Use a policy JSON up to 16 KB.")
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("Invalid policy JSON.") from None
    if (type(doc) is not dict or set(doc) != {"baseline", "rules", "limits"}
            or doc["baseline"] != VERSION):
        raise ValueError("Use a policy exported from this version of the lab.")
    validate(doc["rules"], doc["limits"])
    return doc["rules"], doc["limits"]


def read_cases(raw):
    """Strict template for synthetic batches. Never used by the customer app."""
    if len(raw) > 2_000_000:
        raise ValueError("CSV exceeds 2 MB.")
    records = []
    seen = set()
    try:
        rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        if rows.fieldnames != list(COLUMNS):
            raise ValueError("Use the exact CSV template headers and order.")
        for i, row in enumerate(rows, 1):
            if i > 5000:
                raise ValueError("Limit each run to 5,000 cases.")
            try:
                key = row["id"]
                if (None in row or None in row.values() or key in seen
                        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", key)):
                    raise ValueError
                seen.add(key)
                a = dict(id=key, amount=int(row["amount"]), term=int(row["term"]),
                         purpose=row["purpose"], income=float(row["income"]),
                         debt=float(row["debt"]), housing=float(row["housing"]),
                         util=float(row["util"]) if row["util"] else None,
                         inq=int(row["inq"]) if row["inq"] else None,
                         bankrupt={"true": True, "false": False}[row["bankrupt"].lower()])
                validate_terms(a)
                if a["util"] is not None and not 0 <= a["util"] <= 1000:
                    raise ValueError
                if a["inq"] is not None and not 0 <= a["inq"] <= 1000:
                    raise ValueError
                records.append(a)
            except (TypeError, KeyError, ValueError, OverflowError):
                raise ValueError(f"Check values and unique demo ID in record {i}.") from None
    except (UnicodeError, csv.Error):
        raise ValueError("Use a UTF-8 CSV matching the template.") from None
    if not records:
        raise ValueError("Include at least one demo record.")
    return records


def scenarios():
    """A reproducible stress grid, not a sampled applicant population."""
    grid = product([30000, 60000, 96000], [36, 60], [10, 22, 32], [20, 65, 95],
                   [0, 3, 6], ["credit_card", "debt_consolidation", "car"])
    return [dict(id=f"SIM-{i:04}", income=inc, amount=15000, term=term, purpose=purpose,
                 debt=round(inc*dti/1200, 2), housing=400, util=util, inq=inq, bankrupt=False)
            for i, (inc, term, dti, util, inq, purpose) in enumerate(grid, 1)]


def score_batch(records):
    inputs = [model_inputs(a) for a in records]
    scores = score_applications(pd.DataFrame(inputs, dtype="string"), MODEL).to_dict("records")
    return {a["id"]: dict(application=a, inputs=x, scorecard=s)
            for a, x, s in zip(records, inputs, scores, strict=True)}


def replay(cases, rules):
    results = {}
    for key, case in cases.items():
        s = case["scorecard"]
        c = decide(case["application"], case["inputs"], s, rules)
        q = c["offer"] or {}
        econ = c["economics"] if q else {}
        results[key] = dict(status=c["status"], reason=" | ".join(c["reasons"]), grade=c["grade"],
                            room=c["room"], amount=q.get("amount", 0), rate=q.get("rate"),
                            dsr=q.get("dsr"), capital_years=q.get("exposure", 0)*.10,
                            loss=econ.get("loss", 0), net=econ.get("net", 0),
                            surplus=econ.get("surplus", 0), p_bad=s["probability_bad"],
                            score=s["score"])
    return pd.DataFrame.from_dict(results, orient="index").rename_axis("case_id")


def metrics(df):
    counts = df.status.value_counts()
    principal = df.amount.sum()
    capital = df.capital_years.sum()
    n = len(df)
    return dict(offers=(df.amount > 0).sum()/n, approved=counts.get("Approved", 0)/n,
                reduced=counts.get("Counteroffer", 0)/n, review=counts.get("Manual review", 0)/n,
                declined=counts.get("Declined", 0)/n, principal=principal,
                bad=(df.amount*df.p_bad).sum()/principal if principal else math.nan,
                loss=df.loss.sum(), net=df.net.sum(), surplus=df.surplus.sum(),
                raroc=df.net.sum()/capital if capital else math.nan)


def guard(m, limits):
    if not m["principal"]:
        return "STOP", "No offers to evaluate"
    issues = []
    if m["bad"] >= limits["stop_bad"]/100:
        issues.append("P(Bad) at or above stop")
    if m["loss"] > limits["max_loss"]:
        issues.append("Loss budget exceeded")
    if m["offers"] < limits["min_offer"]/100:
        issues.append("Offer share below floor")
    if m["raroc"] < limits["min_return"]/100:
        issues.append("RAROC below floor")
    if m["surplus"] <= 0:
        issues.append("Non-positive economic profit")
    if issues:
        return "STOP", " · ".join(issues)
    if m["bad"] >= limits["watch_bad"]/100:
        return "WATCH", "P(Bad) at or above watch"
    return "PASS", "Within limits"


def impact(base, trial):
    out = base.join(trial.drop(columns=["p_bad", "score"]), lsuffix="_old", rsuffix="_new")
    for k in ("amount", "loss", "surplus"):
        out["delta_"+k] = trial[k] - base[k]
    out["changed"] = (base[["status", "reason", "grade", "amount", "rate"]].fillna(0)
                      != trial[["status", "reason", "grade", "amount", "rate"]].fillna(0)).any(axis=1)
    return out


def compare(cases, rules, limits):
    """Vary only capacity and score. Every row uses the same scores and costs."""
    validate(rules, limits)
    base = replay(cases, CHAMPION)
    trial = replay(cases, rules)
    ranking = []

    def add(name, config, df):
        m = metrics(df)
        flag, reason = guard(m, limits)
        ranking.append(dict(policy=name, dsr=config["dsr_pct"], cut=config["min_score"],
                            flag=flag, reason=reason, **m))

    add("Champion", CHAMPION, base)
    add("Challenger", rules, trial)
    dsr = rules["dsr_pct"]
    for cap, cut in product([dsr-5, dsr, dsr+5], sorted({rules["min_score"], 550, 560, 570})):
        other = dict(rules, dsr_pct=cap, min_score=cut)
        if 10 <= cap <= 80 and other not in (rules, CHAMPION):
            add("Grid", other, replay(cases, other))
    return impact(base, trial), pd.DataFrame(ranking)


def best_candidate(ranking):
    eligible = ranking[ranking.flag != "STOP"]
    if eligible.empty:
        return None
    # Stable tie break favours the baseline when extra restrictions change nothing.
    return eligible.loc[eligible.surplus.idxmax()]

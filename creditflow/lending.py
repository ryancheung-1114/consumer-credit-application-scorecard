"""Shared server-side policy for the two RyanCredit demo apps. Fictional data only."""
from bisect import bisect_right
from functools import lru_cache
import json
import math
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.score import score_applications

MODEL = json.loads((ROOT / "models/scorecard_spec.json").read_text(encoding="utf-8"))
VERSION = "DEMO-1.0"
CASES = {a["id"]: a for a in json.loads('''[{"id":"LC-01","amount":10000,"term":36,"purpose":"debt_consolidation","income":68000,"debt":988.27,"housing":0,"util":50,"inq":2,"bankrupt":false},
{"id":"LC-02","amount":15000,"term":36,"purpose":"car","income":96000,"debt":420,"housing":650,"util":13,"inq":0,"bankrupt":false},
{"id":"LC-03","amount":25000,"term":36,"purpose":"credit_card","income":60000,"debt":900,"housing":800,"util":33,"inq":1,"bankrupt":false},
{"id":"LC-04","amount":10000,"term":36,"purpose":"credit_card","income":85000,"debt":480,"housing":0,"util":26,"inq":6,"bankrupt":false},
{"id":"LC-05","amount":10000,"term":36,"purpose":"home_improvement","income":90000,"debt":400,"housing":0,"util":28,"inq":1,"bankrupt":true},
{"id":"LC-06","amount":8000,"term":36,"purpose":"car","income":76000,"debt":750,"housing":0,"util":35,"inq":null,"bankrupt":false},
{"id":"LC-07","amount":10000,"term":60,"purpose":"debt_consolidation","income":68000,"debt":988.27,"housing":0,"util":50,"inq":2,"bankrupt":false}]''')}
FIELDS = ("id", "amount", "term", "purpose", "income", "debt", "housing")
CHAMPION = json.loads(Path(__file__).with_name("credit_policy.json").read_text(encoding="utf-8"))
CAP = CHAMPION["dsr_pct"] / 100


def clean(raw):
    """Accept only the application fields. Bureau values always come from the fixture."""
    if not isinstance(raw, dict) or not all(k in raw for k in FIELDS):
        raise ValueError("Incomplete application.")
    a = {k: raw[k] for k in FIELDS}
    if not isinstance(a["id"], str) or a["id"] not in CASES:
        raise ValueError("Unknown demo profile.")
    validate_terms(a)
    return {**CASES[a["id"]], **a}


def validate_terms(a):
    if not isinstance(a["purpose"], str) or a["purpose"] not in MODEL["binning_rules"]["purpose"]["mapping"]:
        raise ValueError("Invalid loan purpose.")
    if type(a["term"]) is not int or a["term"] not in (36, 60):
        raise ValueError("Invalid term.")
    if type(a["amount"]) is not int or not 1000 <= a["amount"] <= 40000 or a["amount"] % 100:
        raise ValueError("Use increments of $100 between $1,000 and $40,000.")
    for k in ("income", "debt", "housing"):
        n = a[k]
        if type(n) not in (int, float) or not 0 <= n <= (1e8 if k == "income" else 1e7) or round(n, 2) != n:
            raise ValueError("Invalid financial details.")
    if a["income"] <= 0:
        raise ValueError("Annual income must be positive.")


@lru_cache(maxsize=32000)
def _schedule(amount, rate, term):
    """Nominal annual rate in whole percent. Interest and payments rounded to cents."""
    balance = amount * 100
    r = rate / 1200
    monthly = int(balance * r / (1 - (1 + r) ** -term) + .5)
    interest = exposure = 0
    for month in range(1, term + 1):
        exposure += balance / 1200
        cost = (balance * rate + 600) // 1200
        interest += cost
        last = balance + cost if month == term else monthly
        balance += cost - last
    return dict(amount=amount, rate=rate/100, monthly=monthly/100, last=last/100,
                peak=max(monthly, last)/100, total=amount+interest/100,
                interest=interest/100, exposure=exposure)


def schedule(amount, rate, term):
    # Only generic repayment schedules are shared across users.
    return _schedule(amount, rate, term).copy()


@lru_cache(maxsize=80)
def payment_steps(rate, term):
    return tuple(_schedule(n, rate, term)["peak"] for n in range(1000, 40001, 100))


def quote(a, amount, rate, prob):
    q = schedule(amount, rate, a["term"])
    q["dsr"] = (a["debt"] + a["housing"] + q["peak"]) * 12 / a["income"]
    loss = amount * prob * .70 * .60
    years = q["exposure"]
    net = q["interest"] - years * .055 - loss
    return q, dict(loss=loss, funding=years*.04, operating=years*.015, net=net,
                   raroc=net/(years*.10), surplus=net-years*.10*.12)


def model_inputs(a):
    dti = Decimal(round(a["debt"] * 100)) * 1200 / Decimal(round(a["income"] * 100))
    x = dict(annual_inc=a["income"], dti=float(dti.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)),
             purpose=a["purpose"], revol_util=a["util"], inq_last_6mths=a["inq"], term_months=a["term"])
    return x


def assess(raw, cleared=False):
    a = clean(raw)
    x = model_inputs(a)
    s = score_applications(pd.DataFrame([x], dtype="string"), MODEL).iloc[0].to_dict()
    return decide(a, x, s, CHAMPION, cleared=cleared)


def decide(a, x, s, rules, *, cleared=False):
    """Replay one frozen score. Only the workbench can clear soft alerts."""
    p = s["probability_bad"]
    if not math.isfinite(p) or not 0 <= p <= 1:
        raise ValueError("Scoring error.")
    grade = next((g for g in "ABCD" if p <= rules[g.lower()+"_max_pct"]/100), "E")
    rate = rules.get(grade.lower()+"_rate_pct")
    room = a["income"]/12 * (rules["dsr_pct"]/100) - a["debt"] - a["housing"]
    policy = VERSION if rules == CHAMPION else "Challenger"
    case = dict(application=a, inputs=x, scorecard=s, grade=grade, policy=policy,
                room=room, offer=None, economics=None, requested=None)

    def finish(status, *codes):
        return dict(case, status=status, reasons=list(codes))

    hard, review = [], []
    if a["bankrupt"]:
        target = hard if rules["bankruptcy"] == "Declined" else review
        target.append("R01 · Bankruptcy record")
    if a["income"] < rules["min_income"]:
        hard.append("R02 · Income below minimum")
    if hard:
        return finish("Declined", *hard)
    if s["review_required"]:
        review.append("R03 · Untrained input")
    if a["util"] is None or a["inq"] is None:
        review.append("R04 · Incomplete bureau report")
    if review:
        return finish("Manual review", *review)
    if not cleared:
        if a["inq"] >= rules["inq_from"]:
            review.append("R05 · Recent enquiries")
        if a["util"] > rules["util_over_pct"]:
            review.append("R06 · High utilisation")
        if review:
            return finish("Manual review", *review)
    if rules["min_score"] and s["score"] < rules["min_score"]:
        return finish("Declined", "R13 · Score below cut-off")
    if grade == "E":
        return finish("Declined", "R07 · Risk ceiling")
    if grade == "D":
        return finish("Manual review", "R08 · No standard price for grade D")
    amount = a["amount"]
    q = schedule(amount, rate, a["term"])
    case["requested"] = dict(q, dsr=(a["debt"]+a["housing"]+q["peak"])*12/a["income"])
    if q["peak"] > room + 1e-9:
        steps = bisect_right(payment_steps(rate, a["term"]), room + 1e-9)
        amount = 900 + 100 * steps
    if amount < 1000:
        return finish("Declined", "R09 · Insufficient capacity")
    q, econ = quote(a, amount, rate, p)
    case["economics"] = econ
    # Keep the economic capital charge fixed across scenarios.
    if econ["raroc"] < rules["min_raroc_pct"]/100:
        return finish("Manual review", "R10 · Return below hurdle")
    case["offer"] = q
    if amount < a["amount"]:
        return finish("Counteroffer", "R11 · Limit reduced for affordability")
    return finish("Approved", "R12 · Policy checks passed")


def public_reply(raw):
    case = assess(raw)
    q = case["offer"]
    fields = ("amount", "rate", "monthly", "last", "interest", "total", "dsr")
    return dict(status=case["status"], offer={k: q[k] for k in fields} if q else None)


def review_case(case, action, amount, note):
    """Resolve only soft bureau alerts. Repeat capacity, risk and return checks."""
    if not isinstance(note, str) or not 8 <= len(note.strip()) <= 500:
        raise ValueError("Provide a reason of 8–500 characters.")
    if action in ("Decline", "Request documents"):
        return {"status": "Declined" if action == "Decline" else "Documents requested", "offer": None}
    if action not in ("Approve", "Reduce limit"):
        raise ValueError("Unknown action.")
    a = case["application"]
    limit = assess(a, cleared=True)["offer"]
    if not limit:
        raise ValueError("Approval blocked. Resolve missing data or policy constraints first.")
    if action == "Approve":
        if limit["amount"] < a["amount"]:
            raise ValueError("Select Reduce limit and stay within the affordable ceiling.")
        amount = a["amount"]
    elif type(amount) is not int or amount >= a["amount"]:
        raise ValueError("Enter a lower amount in $100 steps.")
    if amount > limit["amount"]:
        raise ValueError("Amount exceeds the affordable ceiling.")
    result = assess(dict(a, amount=amount), cleared=True)
    if not result["offer"] or result["offer"]["amount"] != amount:
        raise ValueError("Revised amount failed the policy checks.")
    return dict(status="Approved" if action=="Approve" else "Counteroffer",
                offer=result["offer"], economics=result["economics"])

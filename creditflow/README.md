# CreditFlow | Unsecured personal loan simulator

A research demo of Module 2 (online application) and Module 3 (credit decision engine). Use fictional applicants only. The existing Lending Club study, trained scorecard and Python scoring code are unchanged.

## Start the app

**Single file:** Download [web/index.html](web/index.html) using GitHub's Download raw file button. Open the saved file in a modern browser. It works offline, with no external assets, dependencies or real bureau calls. The file contains the full-precision model from `models/scorecard_spec.json`.

**Streamlit:** From the repository root, use a fresh Python 3.12 environment.

```sh
python -m pip install -r creditflow/requirements.txt
python -m streamlit run creditflow/app.py
```

On Streamlit Community Cloud, select this branch and `creditflow/app.py` as the entry point. Use the app-specific requirements next to the entry point. The research requirements at the repository root are unchanged.

In Streamlit, the form sends the six model inputs to the original `src/score.py::score_applications` via a Streamlit component. The page checks the returned bins, points, review flags, score and probability against the standalone implementation before applying the same JavaScript policy. Missing replies and discrepancies block the offer. The rest of the application and the decision stay in the browser. A page reload starts a new demo. No account, persistent loan booking or bank connection is involved.

## Walkthrough

Choose a demo applicant and click **Check eligibility**. Open **Decision trace** for the calculations, reason codes and downloadable JSON. Modify any loan or income input to clear the previous result. An offer can be accepted in the simulated session only.

| Profile | Expected result with default inputs |
|---|---|
| LC-01 | 554.54 points, 17.94% P(Bad), 36 months, approve $10,000 |
| LC-02 | Low-risk approval |
| LC-03 | Reduce $25,000 to $8,700 to fit $300 payment headroom |
| LC-04 | Refer for six enquiries |
| LC-05 | Decline for bankruptcy despite high points |
| LC-06 | Refer for incomplete bureau data and untrained input |
| LC-07 | Same points as LC-01, 33.32% P(Bad), 60 months, decline |

## Scope and assumptions

* Source model version at creation is `d95c6c7d7897e898fd4ae5fe5574580c10f08753`. Historical target is recorded Charged Off or Default against Fully Paid in originated individual standard-policy loans. Follow-up varies. The 2014 term intercepts apply to 36 and 60 months. The model gives neither a 12-month default probability nor a current all-applicant loss forecast.
* Pre-loan DTI is approximated from monthly non-mortgage payments / gross monthly income in percentage points rounded to two decimals. LC-01 uses $988.27 / ($68,000 / 12) to reproduce 17.44. The mortgage enters the affordability check separately. Existing obligations remain in place even when the purpose is debt consolidation. No FICO, employment, home ownership or requested amount term was added to the five predictors.
* The **POLICY** object in `web/index.html` is illustrative. The model coefficients and bin boundaries are frozen. Prices, cutoffs, capacity and economics have no claim to optimality or regulatory approval. The initial 14% quote is indicative. The final quote uses the selected grade and term.
* Independent bankruptcy and income rules take priority, then data and bureau referrals, then the grade by unrounded contract probability. A/B/C use 10/14/19% nominal annual rates up to 8/14/20% P(Bad). Refer above 20% through 30%, decline above 30%. Missing utilisation has a trained model bin but still triggers a separate policy referral. Untrained bins always prevent automatic offers.
* For USD 1,000–40,000 search down from the request in $100 increments. Compute monthly interest on declining principal, round instalments and interest to cents, adjust the final payment, then enforce a peak DSR of 40%. Check the economic hurdle on the largest affordable candidate. Reprice after a change of term. A change of amount alone leaves the five raw model fields unchanged.
* Approximate loss = P(Bad) × 70% LGD × 60% of principal. Balance-years = sum of monthly opening principal / 12. Net = scheduled interest − 5.5% × balance-years − loss. Indicative RAROC = net / (10% × balance-years). Refer if net falls short of a 12% annual hurdle on those capital-years. This proxy ignores default timing, prepayment, foregone interest, recovery timing and taxes. It can overstate returns.
* All policy decisions execute client-side for demonstration. Real underwriting would require controlled server-side decisions, independently validated data, approvals, security, fairness review and monitoring.

## Checks

Run from the repository root with Node 18+ and the app requirements installed.

```sh
node creditflow/check.cjs
python creditflow/check_parity.py
```

The first command compares the embedded specification with the repository JSON and checks rules, rounding, boundaries, resets and simulated UI events. The second compares all output columns to the original Python scorer over the published records, categories, cut points and missing or invalid states. When changing the model, replace the MODEL literal from the repository JSON and rerun both checks.

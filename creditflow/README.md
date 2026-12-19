# RyanCredit | Two Streamlit apps

Only use fictional applicants. Both servers call the original Python scorecard through `lending.py`. Deploy the two entry points as separate apps from branch `creditflow-modules-2-3`. Leave the existing loan URL pointed at `creditflow/app.py`.

| Audience | Entry point | Capability |
| --- | --- | --- |
| Customer | `creditflow/app.py` | Estimate payment, check eligibility, accept a simulated offer, download application JSON |
| Staff | [creditflow/risk_app.py](https://share.streamlit.io/deploy?repository=ryancheung-1114%2Fconsumer-credit-application-scorecard&branch=creditflow-modules-2-3&mainModule=creditflow%2Frisk_app.py) | Underwriting workbench, decision trace, officer review, strategy, monitoring and Policy lab |

## Deploy the staff console

[Create a separate Streamlit app](https://share.streamlit.io/deploy?repository=ryancheung-1114%2Fconsumer-credit-application-scorecard&branch=creditflow-modules-2-3&mainModule=creditflow%2Frisk_app.py). Confirm the branch, entry point and a distinct URL. In Advanced settings → Secrets set `RISK_PASSWORD` to a quoted, randomly generated string of at least 16 characters. Keep the value outside Git and use it only in the staff app. The console stays locked without it. Use Streamlit sharing settings to limit access to specific people. This demo gate is suitable for synthetic cases only. Source code and illustrative policy assumptions remain public.

For an existing deployment, open the **staff app** in Community Cloud → Settings → Secrets. Put `RISK_PASSWORD` on the first line, above any section headers. Use straight double quotes around the value, including numeric strings. Save the change. Enter just the password in the sign-in form. The minimum is 16 characters excluding surrounding whitespace. A single [secrets] wrapper is also supported. Keep only one definition.

If the console is locked, RC01 indicates a missing key, RC02 a non-string value, RC03 a short passphrase, RC04 unavailable or unreadable Secrets and RC05 duplicate settings. Share only the code when requesting help.

For local testing, set the staff secret in a private environment or local Streamlit secrets. In two terminals run the following after installing the dependencies.

```sh
python -m pip install -r creditflow/requirements.txt
python -m streamlit run creditflow/app.py --server.port 8501
python -m streamlit run creditflow/risk_app.py --server.port 8502
```

## Walkthrough

1. In the customer demo, select LC-01, check eligibility, then click Download demo application. The customer receives a limited offer summary. The file contains application fields only.
2. Sign in to the staff app. Import the JSON or use the seven built-in cases. Inputs are unverified demo data. The server replaces bureau fields from the selected fixture and reruns scoring. Identical imports reuse the same session case. For LC-04, verify the enquiry referral, enter an alias and rationale, then record a decision. Hard stops and incomplete reports block approval. Changing a limit repeats policy checks.
3. Export the history before signing out. Reviews are session-local and never update the customer page. The demo uses no shared database or durable audit store. An officer alias is self-reported.
4. In Risk strategy, compare all booked loans and each term separately. The cut-off simulator reads `results/cutoff_simulation.csv` and the model panel reads `results/holdout_metrics.csv`. Cut-off choices and hypothetical margins affect only the analysis. Historical outcomes and the session funnel are separate.

The previous standalone [research demo](web/index.html) is retained as an offline reference for parity tests. The public server serves only the customer component in `customer/`.

| Profile | Expected result with default inputs |
|---|---|
| LC-01 | 554.54 points, 17.94% P(Bad), 36 months, approve $10,000 |
| LC-02 | Low-risk approval |
| LC-03 | Reduce $25,000 to $8,700 to fit $300 payment headroom |
| LC-04 | Refer for six enquiries |
| LC-05 | Decline for bankruptcy despite high points |
| LC-06 | Refer for incomplete bureau data and untrained input |
| LC-07 | Same points as LC-01, 33.32% P(Bad), 60 months, decline |

## Policy lab · staff simulation

1. Sign in and open **Policy lab**. The initial challenger lowers peak DSR from 40% to 35%. LC-03's monthly room changes from $300 to $50 and its offer from $8,700 to $1,400. The model score stays fixed. Inspect the migration table and export per-case decisions, reasons, limits and economics.
2. Expand **Edit decision rules & risk appetite**. Change eligibility, score cut-off (0 disables), repayment capacity, grade ceilings, annual rates or the loan RAROC floor. A–D ceilings are inclusive. D is referred and E declined. Use **Save challenger JSON** to keep rules and limits. Restore a saved file with **Load policy JSON**. Reset reloads the champion and default limits. No write to the customer app, Git or officer history occurs.
3. Choose the workbench before officer actions, 486 deterministic stress combinations, or fictional CSV records. Download the template for exact headers. Each ID is unique, starts with a letter or digit and allows letters, digits, underscores and hyphens (40 characters max). Use a known purpose, 36 or 60 months, dollars for amounts, annual income, monthly debt excluding housing and monthly housing separately. Enter utilisation in percentage points, enquiries as whole numbers and bankruptcy as True or False. Leave missing utilisation or enquiries blank. The server always recomputes scores. Keep all real applicant data out of this demo.
4. Compare offered balances, predicted Bad weighted by offered principal, expected loss, portfolio RAROC and economic profit at full take-up. No offer means zero contribution. Aggregate RAROC divides total net by total capital-years. The 12% capital charge is fixed, even if the minimum acceptable loan RAROC changes.
5. Review the risk/return chart and the candidate table. The search varies DSR by ±5 percentage points and tests the selected score floor plus 550, 560 and 570. Other challenger settings stay fixed. The champion is always included. WATCH is eligible. STOP excludes candidates at or above the Bad stop, above the batch loss budget, below either floor, with zero offers or with non-positive economic profit. These are simulated controls. The selected candidate only updates the comparison when requested. Results apply to the tested grid and batch.
6. For recorded outcomes, open **Risk strategy**. The historical table covers 84,175 funded loans. Its aggregate cut-offs cannot support joint rule replay or estimate an applicant approval rate. All Policy lab cases are fictional and separate from those historical results.

The champion lives in [credit_policy.json](credit_policy.json). The two staff exports use fractions for rates and USD for money in CSV, whole percentage points in the policy JSON. Run `python creditflow/check_policy.py` to test policy replay separately.

## Scope and assumptions

* Source model version at creation is `d95c6c7d7897e898fd4ae5fe5574580c10f08753`. Historical target is recorded Charged Off or Default against Fully Paid in originated individual standard-policy loans. Follow-up varies. The 2014 term intercepts apply to 36 and 60 months. The model gives neither a 12-month default probability nor a current all-applicant loss forecast.
* Pre-loan DTI is approximated from monthly non-mortgage payments / gross monthly income in percentage points rounded to two decimals. LC-01 uses $988.27 / ($68,000 / 12) to reproduce 17.44. The mortgage enters the affordability check separately. Existing obligations remain in place even when the purpose is debt consolidation. No FICO, employment, home ownership or requested amount term was added to the five predictors.
* The **POLICY** object in `web/index.html` is illustrative. The model coefficients and bin boundaries are frozen. Prices, cutoffs, capacity and economics have no claim to optimality or regulatory approval. The initial 14% quote is indicative. The final quote uses the selected grade and term.
* Independent bankruptcy and income rules take priority, then data and bureau referrals, then the grade by unrounded contract probability. A/B/C use 10/14/19% nominal annual rates up to 8/14/20% P(Bad). Refer above 20% through 30%, decline above 30%. Missing utilisation has a trained model bin but still triggers a separate policy referral. Untrained bins always prevent automatic offers.
* For USD 1,000–40,000 select the largest affordable amount up to the request in $100 increments. Compute monthly interest on declining principal, round instalments and interest to cents, adjust the final payment, then enforce a peak DSR of 40%. Check the economic hurdle on the largest affordable candidate. Reprice after a change of term. A change of amount alone leaves the five raw model fields unchanged.
* Approximate loss = P(Bad) × 70% LGD × 60% of principal. Balance-years = sum of monthly opening principal / 12. Net = scheduled interest − 5.5% × balance-years − loss. Indicative RAROC = net / (10% × balance-years). Refer if net falls short of a 12% annual hurdle on those capital-years. This proxy ignores default timing, prepayment, foregone interest, recovery timing and taxes. It can overstate returns.
* The hosted customer app evaluates the demo policy in Python. The historical offline reference uses JavaScript. Real underwriting would require controlled server-side decisions, independently validated data, approvals, security, fairness review and monitoring.

## Checks

Run from the repository root with Node 18+ and the app requirements installed.

```sh
python creditflow/check_lending.py
node creditflow/check.cjs
python creditflow/check_parity.py
```

The first command tests the shared server policy. The Node command compares the embedded specification with the repository JSON and checks rules, rounding, boundaries, resets and simulated UI events. The parity check compares all output columns to the original Python scorer over the published records, categories, cut points and missing or invalid states. When changing the model, replace the MODEL literal from the repository JSON and rerun both checks.

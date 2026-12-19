"""Independent, password-gated RyanCredit staff demo. No production borrower data."""
import hashlib
import hmac
import json
import os
from datetime import datetime, timezone

import altair as alt
import pandas as pd
import streamlit as st

from streamlit.errors import StreamlitSecretNotFoundError

from staff_access import read_password
from lending import CASES, CAP, MODEL, ROOT, VERSION, assess, review_case

st.set_page_config(page_title="RyanCredit · Risk Console", layout="wide")
state = st.session_state
st.markdown("""<style>
.block-container {max-width:1320px;padding-top:2.6rem}
[data-testid="stMetric"]{background:#f0f7f4;color:#123831;border:1px solid #dcebe4;border-radius:14px;padding:14px}
[data-testid="stMetric"] label{color:#325951}
[data-testid="stMetricValue"]{font-size:1.65rem}
[data-testid="stTabs"] button p{font-weight:650}
.cf-head{background:#103e38;color:#fff;padding:22px 26px;border-radius:16px;margin:0 0 14px}
.cf-head b{font-size:1.7rem;letter-spacing:-.7px}
.cf-head span{display:block;color:#c4f398;letter-spacing:.13em;font-weight:650;font-size:.74rem;margin-bottom:4px}
</style><div class="cf-head"><span>RyanCredit &nbsp; / &nbsp; STAFF SANDBOX</span><b>Risk Console</b></div>""", unsafe_allow_html=True)


def authenticate():
    try:
        secret, issue = read_password(st.secrets, os.environ)
    except (FileNotFoundError, StreamlitSecretNotFoundError):
        secret, issue = read_password({}, os.environ)
        if issue:
            issue = "RC04"
    if issue:
        state.clear()
        messages = {
            "RC01": "RISK_PASSWORD missing. 請檢查大寫鍵名，並將設定移到所有 [分區] 之前。",
            "RC02": "Text required. 請用英文直雙引號包住密碼，包括純數字密碼。",
            "RC03": "Passphrase too short. 請使用至少 16 個字元，首尾空格不計。",
            "RC04": "Secrets unavailable. 請檢查後台 App 的 Secrets 是否已儲存及符合 TOML 格式。",
            "RC05": "Duplicate configuration. 請只保留最上方的一個 RISK_PASSWORD 設定。",
        }
        st.warning(f"Console locked · {issue} · {messages[issue]}")
        st.caption("Risk Console → Settings → Secrets · 請在此後台的設定頁填寫，勿在對話中傳送密碼。")
        st.code('RISK_PASSWORD = "填入你的密碼"', language="toml")
        st.caption("保留英文直引號，將引號內的文字換成自己的密碼，再按 Save。")
        st.stop()
    if secret is None:
        st.stop()
    fingerprint = hashlib.sha256(secret.encode()).hexdigest()
    if state.get("auth") == fingerprint:
        return
    with st.form("login", clear_on_submit=True):
        password = st.text_input("Staff passphrase", type="password")
        if st.form_submit_button("Sign in", type="primary"):
            if hmac.compare_digest(password.encode(), secret.encode()):
                state.auth = fingerprint
                st.rerun()
            else:
                st.error("Sign-in failed.")
    st.stop()


authenticate()
if "cases" not in state:
    state.cases = {key: assess(a) for key, a in CASES.items()}
    state.events = []
    state.final = {}
    state.pick = "LC-04"

left, right = st.columns([5, 1])
left.caption("Fictional applications · Session-only records · Export before closing this page")
if right.button("Sign out", use_container_width=True):
    state.clear()
    st.rerun()


def money(n):
    return f"${n:,.2f}"


def metrics(items):
    for col, (label, value) in zip(st.columns(len(items)), items):
        col.metric(label, value)


def download(obj, name, label):
    st.download_button(label, json.dumps(obj, indent=2, ensure_ascii=False), name, "application/json")


def status(key):
    return state.final.get(key, state.cases[key])["status"]


def upload():
    with st.expander("Import a demo application"):
        st.caption("Choose the JSON downloaded from the customer app. Only the application fields are used. Bureau data is looked up again.")
        file = st.file_uploader("Customer application", type=["json"])
        if st.button("Import & rescore", disabled=file is None):
            try:
                if file.size > 65536:
                    raise ValueError
                data = json.loads(file.getvalue())
                if not isinstance(data, dict) or data.get("simulation") is not True:
                    raise ValueError
                case = assess(data["application"])
                key = "APP-" + hashlib.sha256(json.dumps(case["application"], sort_keys=True).encode()).hexdigest()[:10].upper()
                state.cases.setdefault(key, case)
                state.pick = key
                st.success(f"{key} · Application loaded")
            except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
                st.error("Choose a valid RyanCredit demo JSON under 64 KB.")


def workbench():
    upload()
    ids = list(state.cases)
    metrics([("Cases", len(ids)), ("Pending review", sum(status(k)=="Manual review" for k in ids)),
             ("Officer actions", len(state.events)), ("Offers", sum(status(k) in ("Approved","Counteroffer") for k in ids))])
    key = st.selectbox("Choose application", ids, key="pick",
                       format_func=lambda k: f"{k}   ·   {status(k)}   ·   {money(state.cases[k]['application']['amount'])}")
    case = state.cases[key]
    a, x, s = case["application"], case["inputs"], case["scorecard"]
    with st.expander("View queue"):
        st.dataframe(pd.DataFrame([{"Case": k, "Term": c["application"]["term"],
            "Request": money(c["application"]["amount"]), "Score": round(c["scorecard"]["score"],2),
            "Grade": c["grade"], "System": c["status"], "Current": status(k)}
            for k,c in state.cases.items()]), hide_index=True, use_container_width=True)
    left, right = st.columns([1.25, 1], gap="medium")
    with left:
        st.subheader("Decision trace")
        st.caption(f"{a['id']} · {a['term']} months · {VERSION} · {MODEL['primary_model']}")
        metrics([("Points", f"{s['score']:.2f}"), ("Contract P(Bad)", f"{s['probability_bad']:.2%}"), ("Grade", case["grade"])])
        rows = []
        for field, coef in MODEL["coefficients"].items():
            label = s[field+"_bin"]
            rows.append({"Input": field, "Value": str(x[field]) if x[field] is not None else "Missing",
                         "Bin": label, "WoE": round(MODEL["binning_rules"][field]["woe"][label], 4),
                         "Points": round(s[field+"_points"], 3), "Review": bool(s[field+"_review"])})
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        base = MODEL["scale"]["base_points"]
        st.caption(f"Base {base:.3f}   +   contributions {s['score']-base:+.3f}   =   {s['score']:.3f} points. Probabilities reflect recorded contract outcomes.")
        with st.expander("Compare 36 and 60 months"):
            for term in (36,60):
                other = assess(dict(a, term=term))
                st.write(f"{term} months · {other['scorecard']['probability_bad']:.2%} · Grade {other['grade']} · {other['status']}")
        st.subheader("Repayment capacity")
        debt = a["debt"] + a["housing"]
        st.table(pd.DataFrame([
            ("Gross monthly income",money(a["income"]/12)), ("Debt incl. mortgage",money(debt)),
            ("Existing DSR",f"{debt*12/a['income']:.2%}"), (f"Monthly headroom at {CAP:.0%}",money(case["room"])),
            ("Requested peak DSR",f"{case['requested']['dsr']:.2%}" if case["requested"] else "Not quoted"),
            ("Bankruptcy record","Yes" if a["bankrupt"] else "No")], columns=["Measure","Value"]).set_index("Measure"))
    with right:
        st.subheader("Underwriting")
        st.info("System · " + case["status"] + "  \n" + "  \n".join(case["reasons"]))
        current = state.final.get(key,case)
        if key in state.final:
            st.success("Officer · " + current["status"])
        q = current["offer"]
        if q:
            st.write(f"**{money(q['amount'])}** at {q['rate']:.2%} · {money(q['monthly'])}/month · peak DSR {q['dsr']:.2%}")
        econ = current.get("economics")
        if econ:
            with st.expander("Offer economics"):
                for k,label in [("loss","Loss proxy"),("funding","Funding"),("operating","Operating"),
                                ("net","Net contribution"),("surplus","Economic surplus")]:
                    st.text(f"{label}   {money(econ[k])}")
                st.text(f"Indicative RAROC   {econ['raroc']:.2%}")
                st.caption("Scheduled cash flows, 60% EAD, 70% LGD, 10% capital and a 12% annual hurdle. Timing of defaults and prepayments omitted.")
        ceiling = assess(a, cleared=True)["offer"]
        st.caption("After resolving soft bureau alerts, maximum eligible limit is " + (money(ceiling["amount"]) if ceiling else "unavailable") + ". Missing data and hard rules block approval.")
        with st.form("review_"+key, clear_on_submit=True):
            officer = st.text_input("Officer alias", max_chars=32)
            action = st.selectbox("Decision", ["Request documents","Approve","Reduce limit","Decline"])
            amount = st.number_input("Revised USD amount · Reduce limit only",1000,40000,
                                     value=ceiling["amount"] if ceiling else a["amount"],step=100)
            note = st.text_area("Reason / evidence", max_chars=500)
            if st.form_submit_button("Record decision",type="primary"):
                try:
                    if not officer.strip():
                        raise ValueError("Enter a demo officer alias.")
                    revised = review_case(case, action, amount, note)
                    original = state.final.get(key,case)
                    state.events.append(dict(case_id=key, when=datetime.now(timezone.utc).isoformat(),
                        officer=officer.strip(), policy=VERSION, action=action, reason=note.strip(),
                        system=case["status"], previous=original["status"], previous_offer=original["offer"],
                        result=revised, override=(case["status"]!=revised["status"] or case["offer"]!=revised["offer"])))
                    state.final[key] = revised
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        history = [e for e in state.events if e["case_id"]==key]
        st.markdown("**Review history**")
        if not history:
            st.caption("No officer action recorded.")
        for e in reversed(history):
            st.text(f"{e['when'][:19]} UTC · {e['officer']}\n{e['previous']} → {e['result']['status']}\n{e['reason']}")
        download(dict(case_id=key, original=case, reviews=history), key+"-review.json","Export case & history")
    if state.events:
        download(state.events,"session-audit.json","Export all officer actions")


def dashboard():
    st.subheader("Cut-off simulator")
    st.caption("Lending Club · Q1 2015 · Funded loans with recorded outcomes. Retention describes this historical book. The simulator leaves the live demo policy unchanged.")
    all_rows = pd.read_csv(ROOT / "results/cutoff_simulation.csv")
    left, right = st.columns([1,2])
    group = left.selectbox("Historical population", ["All loans","36 months","60 months"])
    df = all_rows[all_rows["sample"]==group].copy().reset_index(drop=True)
    base = df.iloc[0]
    cut = right.select_slider("Minimum score",options=df["minimum_score"].dropna().astype(int).tolist(),value=560)
    chosen = df.loc[df.minimum_score==cut].iloc[0]
    metrics([("Retained loans", f"{int(chosen.retained):,}"),("Retained share",f"{chosen.retention:.2%}"),
             ("Observed Bad",f"{chosen.observed_bad:.2%}"),("Predicted Bad",f"{chosen.predicted_bad:.2%}")])
    gap = (chosen.observed_bad-chosen.predicted_bad)*100
    st.caption(f"Compared with all {int(base.retained):,} eligible loans in this group, the screen removes {int(base.retained-chosen.retained):,} loans. Observed Bad changes by {(chosen.observed_bad-base.observed_bad)*100:+.2f} pp. Observed minus predicted at this cut is {gap:+.2f} pp.")
    plot = df.iloc[1:].copy()
    plot["Score"] = plot.minimum_score.astype(int)
    plot = plot.rename(columns={"observed_bad":"Observed","predicted_bad":"Predicted","retention":"Retained"})
    x = alt.X("Score:Q", scale=alt.Scale(domain=[533,582]),axis=alt.Axis(format="d",tickCount=10),title="Minimum score")
    rule = alt.Chart(plot[plot.Score==cut]).mark_rule(color="#cd7d31",strokeDash=[4,3]).encode(x=x)
    c1,c2 = st.columns(2)
    c1.markdown("**Share retained**")
    bars = alt.Chart(plot).mark_bar(size=18,cornerRadiusTopLeft=3,cornerRadiusTopRight=3).encode(
        x=x, y=alt.Y("Retained:Q",axis=alt.Axis(format=".0%"), title=None),
        color=alt.condition(alt.datum.Score==cut,alt.value("#0c665a"),alt.value("#a2cfc0")),
        tooltip=["Score",alt.Tooltip("Retained:Q",format=".2%"),"retained"])
    c1.altair_chart(bars.properties(height=225),use_container_width=True)
    c2.markdown("**Contract Bad rate**")
    long = plot.melt(id_vars=["Score"],value_vars=["Observed","Predicted"],var_name="Series",value_name="Rate")
    lines = alt.Chart(long).mark_line(point=True).encode(x=x,y=alt.Y("Rate:Q",title=None,axis=alt.Axis(format=".1%"),scale=alt.Scale(zero=False)),
        color=alt.Color("Series:N",scale=alt.Scale(range=["#096a56","#b16a22"]),legend=alt.Legend(orient="bottom",title=None)),
        tooltip=["Score","Series",alt.Tooltip("Rate:Q",format=".2%")])
    c2.altair_chart((lines+rule).properties(height=225),use_container_width=True)
    st.subheader("Risk appetite & profitability")
    st.caption("Compare the ten published cut-offs using observed outcomes and hypothetical contract economics. All assumptions apply to each retained loan.")
    l,r = st.columns(2)
    max_bad = l.slider("Maximum observed Bad (%)", 5,35,16)
    min_share = r.slider("Minimum retained share (%)", 0,100,50,5)
    l,m,r = st.columns(3)
    balance = l.number_input("Average principal (USD)",1000,40000,10000,500)
    margin = m.number_input("Pre-loss net margin (%)",0.0,50.0,10.0,.5)
    severity = r.number_input("Loss per Bad (% principal)",0.0,100.0,42.0,1.0)
    df["loss_proxy"] = df.retained * balance * df.observed_bad * severity / 100
    df["net_proxy"] = df.retained * balance * margin / 100 - df.loss_proxy
    df["eligible"] = (df.observed_bad <= max_bad/100) & (df.retention >= min_share/100)
    feasible = df.iloc[1:].loc[lambda t:t.eligible]
    now = df[df.minimum_score==cut].iloc[0]
    metrics([("Loss proxy",money(now.loss_proxy)),("Net proxy",money(now.net_proxy)),("Constraints","Pass" if now.eligible else "Outside")])
    if feasible.empty:
        st.warning("No tested cut-off meets both limits.")
    else:
        best = feasible.loc[feasible.net_proxy.idxmax()]
        msg = f"Highest qualifying net contribution at {int(best.minimum_score)} points · {money(best.net_proxy)} · {best.retention:.2%} retained · {best.observed_bad:.2%} observed Bad."
        if best.net_proxy <= 0:
            st.warning(msg+" No qualifying scenario is profitable.")
        else:
            st.success(msg)
    st.caption("Net proxy = retained count × principal × (contract margin − observed Bad × loss severity). Margin is after funding and operating costs. These are retrospective scenarios, with no rejected applicants, actual cash flows or causal profit estimates.")
    with st.expander("Cut-off comparison and CSV"):
        out = df.copy()
        out["minimum_score"] = out.minimum_score.apply(lambda x:"All" if pd.isna(x) else str(int(x)))
        for k in ["retention","observed_bad","predicted_bad"]:
            out[k] = out[k].map(lambda v:f"{v:.2%}")
        st.dataframe(out.drop(columns=["sample","eligible_booked_loans"]).round(2),hide_index=True,use_container_width=True)
        st.download_button("Download scenario CSV",df.assign(assumed_principal=balance,margin_pct=margin,
            severity_pct=severity,max_bad_pct=max_bad,min_share_pct=min_share).to_csv(index=False),
            "cutoff-scenario.csv","text/csv")
    st.subheader("Model monitoring")
    st.caption("Full cohort before the cut-off · 2014 term intercepts · Recorded contract outcomes")
    data = pd.read_csv(ROOT / "results/holdout_metrics.csv")
    metrics_row = data[(data["sample"]==group)&(data.scenario=="Recorded outcomes")&(data.model==MODEL["primary_model"])].iloc[0]
    metrics([("ROC AUC",f"{metrics_row.auc:.4f}"), ("Gini",f"{2*metrics_row.auc-1:.4f}"),
             ("Brier score",f"{metrics_row.brier:.4f}"),("Log loss",f"{metrics_row.log_loss:.4f}")])
    st.caption(f"Observed {base.observed_bad:.2%} vs predicted {base.predicted_bad:.2%}. Gap {(base.observed_bad-base.predicted_bad)*100:+.2f} pp. The target covers varying follow-up periods.")
    with st.expander("Score bands · reconstructed from cumulative counts"):
        bands=[]
        for i,row in df.iterrows():
            nxt = df.iloc[i+1] if i+1<len(df) else None
            n = row.retained-(nxt.retained if nxt is not None else 0)
            def average(col):
                return (row.retained*row[col]-(nxt.retained*nxt[col] if nxt is not None else 0))/n
            if n:
                label = "< 535" if i==0 else ("580+" if nxt is None else f"{int(row.minimum_score)}–<{int(nxt.minimum_score)}")
                bands.append({"Band":label,"Loans":int(n),"Observed":f"{average('observed_bad'):.2%}",
                              "Predicted":f"{average('predicted_bad'):.2%}"})
        st.dataframe(pd.DataFrame(bands),hide_index=True,use_container_width=True)
    st.subheader("Demo acquisition funnel")
    st.caption("Seven fixtures plus imported cases in this session. These counts are separate from the historical cohort.")
    cases = list(state.cases)
    auto = sum(bool(c["offer"]) for c in state.cases.values())
    referred = sum(c["status"]=="Manual review" for c in state.cases.values())
    offered = [state.final.get(k,state.cases[k])["offer"] for k in cases]
    offers = [q for q in offered if q]
    metrics([("Auto-offer rate",f"{auto/len(cases):.1%}"),("Initial referral",f"{referred/len(cases):.1%}"),
             ("Current offer rate",f"{len(offers)/len(cases):.1%}"),("Current limits",money(sum(q["amount"] for q in offers)))])
    st.caption(f"{len(cases)} cases · {len(state.events)} officer actions · {sum(e['override'] for e in state.events)} actions differed from the system result.")

tab2, tab3, tab4 = st.tabs(["Underwriting workbench","Risk strategy","Policy lab"])
with tab2:
    workbench()
with tab3:
    dashboard()
with tab4:
    from policy_lab import policy_lab
    policy_lab(state.cases)

"""Authenticated Streamlit view for the staff-only policy sandbox."""
import math

import altair as alt
import pandas as pd
import streamlit as st

from lending import CASES, CHAMPION, VERSION
from policy import (ACTIONS, COLUMNS, FIELDS, LIMIT_FIELDS, LIMITS, best_candidate,
                    compare, export_policy, read_cases, read_policy, scenarios, score_batch, validate)


def load_settings(rules, limits):
    for key, value in {**rules, **limits}.items():
        st.session_state["lab_"+key] = value


def controls():
    if "lab_dsr_pct" not in st.session_state:
        load_settings(dict(CHAMPION, dsr_pct=35), LIMITS)
    with st.expander("Edit decision rules & risk appetite"):
        st.caption("Changes rerun the simulation. Use Enter to confirm a number. The champion stays fixed.")
        left, mid = st.columns(2)
        left.button("Reset to champion", on_click=load_settings, args=(CHAMPION, LIMITS))
        mid.button("Try 35% DSR", on_click=load_settings, args=(dict(CHAMPION, dsr_pct=35), LIMITS))
        upload = st.file_uploader("Restore rules and limits", type=["json"], key="lab_import")
        if st.button("Load policy JSON", disabled=upload is None):
            try:
                load_settings(*read_policy(upload.getvalue()))
            except ValueError as err:
                st.error(str(err))
        st.markdown("**Eligibility & affordability**")
        rules = {"bankruptcy": st.selectbox("Bankruptcy action", ACTIONS, key="lab_bankruptcy")}

        def inputs(target, fields, keys, width):
            for pos, key in enumerate(keys):
                if pos % width == 0:
                    cols = st.columns(width)
                label, low, high = fields[key]
                target[key] = cols[pos % width].number_input(label, low, high, step=1,
                                                             key="lab_"+key)

        inputs(rules, FIELDS, list(FIELDS)[:6], 3)
        st.markdown("**Contract P(Bad) ceilings & pricing**")
        inputs(rules, FIELDS, list(FIELDS)[6:10], 4)
        inputs(rules, FIELDS, list(FIELDS)[10:], 3)
        st.caption("Above C through D goes to manual review. Above D is declined. Incomplete bureau data and untrained bins always prevent an automatic offer.")
        st.markdown("**Portfolio limits · both policies**")
        limits = {}
        inputs(limits, LIMIT_FIELDS, LIMIT_FIELDS, 3)
        st.caption("Watch is eligible with a warning. Stop excludes a candidate. Loss budget applies to the whole batch in USD.")
    validate(rules, limits)
    return rules, limits


def population(session):
    source = st.selectbox("Simulation population", ["Workbench · system decisions",
                          "Stress grid · 486 fictional cases", "Upload fictional CSV"])
    if source.startswith("Workbench"):
        st.caption("Includes imported applications. Both policies start before any officer action.")
        return session
    if source.startswith("Stress"):
        st.caption("Balanced combinations of income, term, DTI, utilisation, enquiries and purpose. Fixed $15,000 request and $400 monthly housing. For sensitivity testing only.")
        return score_batch(scenarios())
    st.caption("Synthetic data only · 5,000 rows or 2 MB · unique IDs · USD · annual income · monthly debt and housing · utilisation in percent · blank bureau fields trigger review.")
    template = pd.DataFrame(CASES.values(), columns=COLUMNS).astype({"inq": "Int64"})
    st.download_button("Get CSV template", template.to_csv(index=False), "demo-cases.csv", "text/csv")
    file = st.file_uploader("Fictional applications", type=["csv"])
    if file is not None:
        return score_batch(read_cases(file.getvalue()))


def summary(ranking, changes, rules, limits):
    old, new = ranking.iloc[0], ranking.iloc[1]
    edits = [f"{FIELDS[k][0] if k in FIELDS else 'Bankruptcy'}  {v} → {rules[k]}"
             for k, v in CHAMPION.items() if rules[k] != v]
    st.caption("  •  ".join(edits) if edits else "Rules match the champion.")
    st.caption(f"Watch ≥ {limits['watch_bad']}% · Stop ≥ {limits['stop_bad']}% P(Bad) · "
               f"Loss budget ${limits['max_loss']:,} · Offer floor {limits['min_offer']}% · RAROC floor {limits['min_return']}%")
    for col, name, stats in zip(st.columns(2), ["Champion", "Challenger"], [old, new]):
        msg = f"{name} · {stats.flag} · {stats.reason}"
        {"STOP": col.error, "WATCH": col.warning, "PASS": col.success}[stats.flag](msg)
    cols = st.columns(3)
    cols[0].metric("Decisions or terms changed", f"{int(changes.changed.sum()):,} / {len(changes):,}")
    cols[1].metric("Change in limits", f"${new.principal-old.principal:+,.0f}")
    cols[2].metric("Change in economic profit", f"${new.surplus-old.surplus:+,.2f}")
    rows = []
    for key, label in [("offers", "Auto-offer share"), ("approved", "Full approval"),
                       ("reduced", "Counteroffer"), ("review", "Manual review"), ("declined", "Decline"),
                       ("principal", "Offered limits"), ("bad", "Balance-weighted P(Bad)"),
                       ("loss", "Expected loss proxy"), ("net", "Net contribution"),
                       ("raroc", "Portfolio RAROC"), ("surplus", "Economic profit proxy")]:
        a, b = old[key], new[key]
        money = key in ("principal", "loss", "net", "surplus")
        def fmt(v):
            if pd.isna(v):
                return "—"
            return f"${v:,.2f}" if money else f"{v:.2%}"
        delta = f"${b-a:+,.2f}" if money else f"{100*(b-a):+.2f} pp"
        rows.append((label, fmt(a), fmt(b), delta if math.isfinite(b-a) else "—"))
    st.dataframe(pd.DataFrame(rows, columns=["Measure", "Champion", "Challenger", "Change"]),
                 hide_index=True, use_container_width=True, height=460)
    st.caption("Auto-offers include counteroffers. Only offered amounts contribute to economics. Assumes full take-up. Contract P(Bad) is predicted, with no observed outcomes in this replay.")


def case_view(changes):
    st.subheader("Policy impact")
    pick = st.selectbox("Inspect a case", changes.index.tolist(),
                        index=changes.index.get_loc("LC-03") if "LC-03" in changes.index else 0)
    row = changes.loc[pick]
    st.markdown(f"**{pick}** · {row['score']:.2f} points · {row.p_bad:.2%} P(Bad)")
    st.text(f"Monthly headroom ${row.room_old:,.2f} → ${row.room_new:,.2f}  ·  "
             f"Offered limit ${row.amount_old:,.0f} → ${row.amount_new:,.0f}")
    st.caption(f"Champion · {row.status_old} · {row.reason_old}")
    st.caption(f"Challenger · {row.status_new} · {row.reason_new}")
    with st.expander("Decision migration & case details"):
        st.caption("Rows are champion decisions. Columns are challenger decisions.")
        st.table(pd.crosstab(changes.status_old, changes.status_new, margins=True))
        only = st.checkbox("Show changed decisions or terms only", True)
        data = changes.loc[changes.changed] if only else changes
        columns = ["status_old", "status_new", "amount_old", "amount_new", "delta_amount",
                   "delta_surplus", "reason_old", "reason_new", "grade_old", "grade_new"]
        st.dataframe(data[columns].round(2), use_container_width=True)
    st.download_button("Export case impact CSV", changes.to_csv(), "policy-impact.csv", "text/csv")


def optimisation(ranking, rules, limits):
    st.subheader("Risk-adjusted profit")
    st.caption("Test the challenger at ±5 DSR points within 10–80%, with its current score floor and 550, 560 or 570. The champion competes separately. Highest qualifying total economic profit wins. Ties favour the champion.")
    best = best_candidate(ranking)
    if best is None:
        st.warning("No qualifying strategy. Review the stop reasons below.")
    else:
        note = (f"{best.policy} · DSR {best.dsr}% · Score floor {best.cut or 'off'} · "
                f"Economic profit ${best.surplus:,.2f} · {best.flag}")
        (st.warning if best.flag == "WATCH" else st.success)(note)
        chosen = CHAMPION if best.policy == "Champion" else dict(rules, dsr_pct=int(best.dsr), min_score=int(best.cut))
        if chosen != rules:
            st.button("Compare best as challenger", on_click=load_settings, args=(chosen, limits))
    plot = ranking[ranking.principal > 0]
    if not plot.empty:
        chart = alt.Chart(plot).mark_circle(size=115, opacity=.8).encode(
            x=alt.X("bad:Q", title="Balance-weighted P(Bad)", axis=alt.Axis(format=".1%"), scale=alt.Scale(zero=False)),
            y=alt.Y("surplus:Q", title="Economic profit (USD)", scale=alt.Scale(zero=False)),
            color=alt.Color("flag:N", scale=alt.Scale(domain=["PASS", "WATCH", "STOP"],
                            range=["#06735b", "#c28314", "#bf4756"]), title=None),
            tooltip=["policy", "dsr", "cut", alt.Tooltip("offers:Q", format=".1%"),
                     alt.Tooltip("bad:Q", format=".2%"), alt.Tooltip("surplus:Q", format=",.2f"), "reason"])
        st.altair_chart(chart.properties(height=250), use_container_width=True)
    table = ranking[["policy", "dsr", "cut", "flag", "surplus", "offers", "bad", "loss", "raroc", "reason"]].copy()
    for k in ("offers", "bad", "raroc"):
        table[k] = table[k].map(lambda v: "—" if pd.isna(v) else f"{v:.2%}")
    st.dataframe(table.sort_values("surplus", ascending=False).round(2), hide_index=True, use_container_width=True)
    st.download_button("Export all scenarios CSV", ranking.to_csv(index=False), "policy-grid.csv", "text/csv")
    with st.expander("How returns and limits are calculated"):
        st.write("Loss = offered principal × contract P(Bad) × 60% EAD × 70% LGD. "
                 "Net = scheduled interest less funding (4%), operations (1.5%) on balance-years and loss. "
                 "Capital-years = 10% of balance-years. Portfolio RAROC = total net / total capital-years. "
                 "Economic profit = net less a fixed 12% charge on capital-years. The adjustable loan floor controls referrals only.")
        st.write("STOP applies at the P(Bad) stop threshold, above the loss budget, below either floor, with no offers or with non-positive economic profit. Triggers only screen simulated policies. No production monitoring or automatic suspension.")
        st.caption("Default timing, lost interest, recoveries over time, prepayment and changes in take-up are omitted. Use Risk strategy for historical funded-loan outcomes.")


def policy_lab(session):
    st.subheader("Champion vs Challenger")
    st.caption(f"{VERSION} · Session only · The customer app and officer decisions stay unchanged.")
    try:
        cases = population(session)
        if not cases:
            return
        rules, limits = controls()
        changes, ranking = compare(cases, rules, limits)
    except ValueError as err:
        st.error(str(err))
        return
    summary(ranking, changes, rules, limits)
    st.download_button("Save challenger JSON", export_policy(rules, limits),
                       "challenger.json", "application/json")
    case_view(changes)
    optimisation(ranking, rules, limits)

"""Streamlit entry point for the CreditFlow research demo. Run from the repo root."""
import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from src.score import score_applications

st.set_page_config(page_title="CreditFlow · Loan sandbox", layout="wide")
model = json.loads((HERE.parent / "models/scorecard_spec.json").read_text(encoding="utf-8"))
creditflow = components.declare_component("creditflow", path=str(HERE / "web"))

# A stable widget key keeps the iframe alive while the scorer returns its result.
response = st.session_state.get("score_response", {})
request = creditflow(response=response, key="loan_sandbox", default=None)
if isinstance(request, dict) and request.get("key") != response.get("key"):
    key = request.get("key")
    try:
        x = request["x"]
        columns = [*model["coefficients"], "term_months"]
        if not isinstance(x, dict) or set(x) != set(columns):
            raise ValueError("Unexpected input fields")
        if any(type(v) not in (str, float, int, type(None)) or len(str(v)) > 80
               for v in x.values()):
            raise ValueError("Unexpected input value")
        rows = pd.DataFrame([x], columns=columns, dtype="string")
        result = score_applications(rows, model).iloc[0].to_dict()
        st.session_state.score_response = {"key": key, "result": result}
    except (ValueError, TypeError, KeyError, AssertionError, OverflowError):
        st.session_state.score_response = {"key": key, "error": True}
    st.rerun()

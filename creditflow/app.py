"""Public Streamlit entry point. Only send customer-facing outcomes to the iframe."""
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from lending import public_reply

st.set_page_config(page_title="CreditFlow · Personal loan", layout="wide")
component = components.declare_component("creditflow", path=str(Path(__file__).parent / "customer"))
response = st.session_state.get("loan_reply", {})
request = component(response=response, key="customer_loan_v2", default=None)
if isinstance(request, dict) and request.get("key") != response.get("key"):
    key = request.get("key")
    try:
        result = public_reply(request["application"])
        st.session_state.loan_reply = dict(key=key, result=result)
    except (ValueError, TypeError, KeyError, AssertionError, OverflowError):
        st.session_state.loan_reply = dict(key=key, error=True)
    st.rerun()

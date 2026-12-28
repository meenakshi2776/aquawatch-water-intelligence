import streamlit as st

from src.conservation_advisor import advise
from src.household_estimator import estimate_household
from src.utils import fmt_litres

from . import state


def render() -> None:
    state.page_header("Ways to save", "Advice picked from your records and your household answers, then general good practice.")
    ss = st.session_state
    home = ss.household if ss.household_saved else None
    records = state.records()
    alerts = state.alerts()
    tips = advise(records, alerts, home, estimate_household(home, ss.rates) if home else None, ss.rates)
    personal = [t for t in tips if t.personal]
    general = [t for t in tips if not t.personal]

    st.header("Based on your data")
    if not personal:
        st.markdown("Nothing in your data calls for a change right now." if len(records) or home else
                    "Add records or fill in the household page, and advice that fits your home appears here.")
    for tip in personal:
        st.subheader(tip.title)
        saving = f" Possible saving: about **{fmt_litres(tip.saving_l_per_day)} a day**." if tip.saving_l_per_day else ""
        st.markdown(f"{tip.detail}{saving}")
        st.caption(f"{tip.area}. Why you see this: {tip.because}")
    if any(t.saving_l_per_day for t in personal):
        st.caption("Savings are rough estimates and overlap, so they should not be added together.")
    if home is None:
        st.page_link(state.PAGES["household"], label="Describe your household to get more specific advice")

    st.header("Good practice for any home")
    for tip in general:
        st.markdown(f"**{tip.area}: {tip.title[0].lower() + tip.title[1:]}.** {tip.detail}")

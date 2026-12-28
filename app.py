"""AquaWatch: water use tracking, leak indicators, forecasts and bill estimates.

Author: Meenakshi Singanamala
Run with: streamlit run app.py
"""

from pathlib import Path

import streamlit as st

from src.data_loader import records_to_csv, storage_path
from src.data_validation import empty_records
from src.utils import AUTHOR, FULL_NAME, REPO_URL, TAGLINE
from views import about, advice, bill, device, forecast, household, importer, overview, records, state, unusual

LOGO = str(Path(__file__).parent / "static" / "logo.svg")

st.set_page_config(page_title="AquaWatch", page_icon=":material/water_drop:", layout="wide",
                   menu_items={"About": f"{FULL_NAME}\n\nCreated by {AUTHOR}\n\n{REPO_URL}"})
st.html(f"<style>{state.CSS}</style>")
st.logo(LOGO, size="large")
state.init()

state.PAGES.update({
    "overview": st.Page(overview.render, title="Overview", icon=":material/speed:", url_path="overview", default=True),
    "records": st.Page(records.render, title="My records", icon=":material/edit_note:", url_path="records"),
    "import": st.Page(importer.render, title="Upload CSV", icon=":material/upload_file:", url_path="upload"),
    "unusual": st.Page(unusual.render, title="Unusual use", icon=":material/plumbing:", url_path="unusual-use"),
    "forecast": st.Page(forecast.render, title="Forecast", icon=":material/calendar_month:", url_path="forecast"),
    "bill": st.Page(bill.render, title="Bill estimate", icon=":material/receipt_long:", url_path="bill"),
    "household": st.Page(household.render, title="Household needs", icon=":material/shower:", url_path="household"),
    "advice": st.Page(advice.render, title="Ways to save", icon=":material/water_drop:", url_path="save-water"),
    "about": st.Page(about.render, title="About and method", icon=":material/info:", url_path="about"),
})
P = state.PAGES
page = st.navigation({
    "": [P["overview"]],
    "Your data": [P["records"], P["import"]],
    "Understand": [P["unusual"], P["forecast"]],
    "Plan": [P["bill"], P["household"], P["advice"]],
    "Project": [P["about"]],
})


@st.dialog("Remove all records?")
def confirm_clear() -> None:
    st.write("This removes every record, including the copy saved on this device. Download a copy first if you want to keep them.")
    if st.button("Remove all records", type="primary"):
        state.set_records(empty_records())
        st.rerun()


device.sync()
page.run()

with st.sidebar:
    data = state.records()
    if len(data):
        own = st.session_state.sample is None
        st.markdown(f"**{len(data):,} day{'s' if len(data) != 1 else ''}** {'recorded' if own else 'of example data'}")
        if own:
            st.download_button("Download my records", records_to_csv(data), "aquawatch_records.csv", "text/csv",
                               icon=":material/download:", width="stretch")
            if st.button("Remove all records", icon=":material/delete:", width="stretch", key="clear"):
                confirm_clear()
        elif st.button("Close the example", width="stretch", key="close_example"):
            state.close_sample()
            st.rerun()
    if storage_path():
        st.caption("Your records are saved on this computer.")
    else:
        st.toggle("Remember my records on this device", key="remember",
                  help="Saves them in this browser only, never on the server. Turn this off on a shared computer. "
                       "Turning it off also erases what was saved.")
        if not st.session_state.remember:
            st.caption("Records are lost when you close or refresh the page.")
    st.caption(f"{TAGLINE}  \nCreated by {AUTHOR}")

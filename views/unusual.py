import pandas as pd
import streamlit as st

from src import visualizations as viz
from src.anomaly_detection import MIN_HISTORY, MIN_ISOLATION_FOREST, RISK_LEVELS, detect_continuous_flow, parse_hourly
from src.data_loader import SAMPLE_DIR, FileProblem, read_csv_bytes
from src.utils import fmt_litres, fmt_pct

from . import state

ICONS = {"High": ":material/error:", "Elevated": ":material/warning:", "Watch": ":material/visibility:"}


def _daily() -> None:
    if not state.need_records(MIN_HISTORY, "look for unusual use"):
        return
    alerts, records = state.alerts(), state.records()
    state.plot(viz.unusual_chart(state.analysis()), "unusual")
    st.caption("Expected use is the average of your recent normal days, adjusted for the number of occupants when you record it. "
               "It starts after 14 days.")
    if alerts.empty:
        st.success(f"None of your {len(records)} days stands out as unusually high.")
    else:
        st.header(f"{len(alerts)} unusually high day{'s' if len(alerts) > 1 else ''}")
        risk = st.segmented_control("Show", ["All", *reversed(RISK_LEVELS)], default="All", key="risk_filter") or "All"
        shown = alerts if risk == "All" else alerts[alerts["risk"] == risk]
        if shown.empty:
            st.markdown(f"No days in the {risk} category.")
        for i, row in shown.head(10).iterrows():
            title = f"{row['date']:%d %b %Y}: {fmt_litres(row['actual'])}, {row['pattern'].lower()} ({row['risk']} risk)"
            with st.expander(title, expanded=bool(i == shown.index[0]), icon=ICONS[row["risk"]]):
                state.facts([
                    ("Actual use", fmt_litres(row["actual"]), "What you recorded"),
                    ("Expected use", fmt_litres(row["expected"]), "From your recent normal days"),
                    ("Difference", fmt_pct(row["difference_pct"]), f"{fmt_litres(row['extra_litres'])} more than expected"),
                    ("Risk category", row["risk"], "How far and how long use has been above normal"),
                ])
                st.markdown(f"**Why it was flagged.** {row['reason']}")
                st.markdown(f"**What to do.** {row['action']}")
                st.caption(f"Checks that agreed: {row['methods']}.")
        if len(shown) > 10:
            st.caption(f"Showing the latest 10 of {len(shown)}. All of them are in the table below.")
        with st.expander("See all warnings as a table"):
            table = shown.assign(date=shown["date"].dt.date).drop(columns="extra_litres")
            st.dataframe(table, hide_index=True, column_config={
                "date": "Date", "actual": st.column_config.NumberColumn("Actual (L)", format="%,.0f"),
                "expected": st.column_config.NumberColumn("Expected (L)", format="%,.0f"),
                "difference_pct": st.column_config.NumberColumn("Difference", format="%+.0f%%"),
                "risk": "Risk", "pattern": "Pattern", "methods": "Checks", "reason": "Reason", "action": "What to do"})
            st.download_button("Download the warnings", table.to_csv(index=False), "aquawatch_warnings.csv", "text/csv")
    if len(records) < MIN_ISOLATION_FOREST:
        st.caption(f"With {MIN_ISOLATION_FOREST} days of records, a third check (Isolation Forest) joins in. You have {len(records)}.")


HOURLY_EXAMPLES = {
    "Family of four with a constant leak (synthetic)": "synthetic_household_hourly.csv",
    "One-person flat in Naples (real, WEUSEDTO, CC BY 4.0)": "weusedto_naples_hourly.csv",
}


def _hourly() -> None:
    st.markdown("If you have a smart meter or note readings every hour, this check looks for water that **never stops flowing**. "
                "Homes normally have hours with no use, so a full day without one is a stronger sign of a leak than a high total.")
    source = st.radio("Hourly readings", ["Upload my file", *HOURLY_EXAMPLES], key="hourly_source")
    try:
        if source in HOURLY_EXAMPLES:
            hourly = parse_hourly(pd.read_csv(SAMPLE_DIR / HOURLY_EXAMPLES[source]))
        else:
            upload = st.file_uploader("CSV with columns timestamp and litres", type="csv", key="hourly_upload")
            if upload is None:
                return
            hourly = parse_hourly(read_csv_bytes(upload.getvalue()))
    except (FileProblem, ValueError) as problem:
        st.error(str(problem))
        return
    runs = detect_continuous_flow(hourly)
    state.plot(viz.hourly_chart(hourly, runs), "hourly")
    if not runs:
        st.success("Water stopped at some point in every 24-hour stretch. There is no sign of a constant leak in these readings.")
    for run in runs:
        st.warning(f"**Water flowed in every hour for {run.hours} hours**, from {run.start:%d %b %H:%M} to {run.end:%d %b %H:%M}. "
                   f"The steady part is at least {run.min_litres_per_hour:.1f} L an hour, about {fmt_litres(run.litres_per_day)} a day. "
                   "This is a possible leak, not a confirmed one. Do the 30-minute meter test and check toilets first.")


def render() -> None:
    state.page_header("Unusual use", "Days when you used much more water than your own recent pattern.")
    st.markdown("A warning is a **possible** leak indicator. Guests, cleaning and gardening can look the same. "
                "Only an inspection or a meter test can confirm a leak.")
    daily, hourly = st.tabs(["Daily records", "Hourly readings"])
    with daily:
        _daily()
    with hourly:
        _hourly()

import pandas as pd
import streamlit as st

from src import visualizations as viz
from src.anomaly_detection import (
    MIN_HISTORY, MIN_ISOLATION_FOREST, RISK_LEVELS, SENSITIVITY, detect_continuous_flow, drip_days, mark_run, parse_hourly,
)
from src.data_loader import SAMPLE_DIR, FileProblem, read_csv_bytes
from src.meter_test import MeterTestError, run_meter_test
from src.utils import LEAK, NOT_A_LEAK, fmt_litres, fmt_pct

from . import state

ICONS = {"High": ":material/error:", "Elevated": ":material/warning:", "Watch": ":material/visibility:"}


NOT_CHECKED = "Not checked yet"


def _set_sensitivity() -> None:
    st.session_state.sensitivity = st.session_state.pick_sensitivity
    for name in ("analysis", "alerts"):
        st.session_state.memo.pop(name, None)


def _save_check(run_start: pd.Timestamp, key: str) -> None:
    found = st.session_state[key]
    state.set_records(mark_run(state.records(), state.alerts(), run_start, None if found == NOT_CHECKED else found))
    state.flash("Saved. Days marked 'Not a leak' now count as normal use." if found == NOT_A_LEAK else "Saved.")


def _check_result(row: pd.Series) -> None:
    """Ask what the user found. The answer teaches the baseline."""
    if st.session_state.sample:
        st.caption("With your own records you can note here what you found, and the app learns from it.")
        return
    key = f"check_{row['date']:%Y%m%d}_{st.session_state.version}"
    options = [NOT_CHECKED, LEAK, NOT_A_LEAK]
    st.radio("What did you find?", options, options.index(row["check"]) if row["check"] in options else 0, horizontal=True,
             key=key, on_change=_save_check, args=(row["run_start"], key),
             help="Applies to all days in this run of warnings.")


def _daily() -> None:
    if not state.need_records(MIN_HISTORY, "look for unusual use"):
        return
    names = list(SENSITIVITY)
    st.select_slider("How sensitive should the check be?", names, st.session_state.sensitivity, key="pick_sensitivity",
                     on_change=_set_sensitivity, help="Choose fewer warnings if your use naturally jumps around from day to day.")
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
                st.caption(f"Checks that flagged it: {row['methods']}.")
                _check_result(row)
        if len(shown) > 10:
            st.caption(f"Showing the latest 10 of {len(shown)}. All of them are in the table below.")
        with st.expander("See all warnings as a table"):
            table = shown.assign(date=shown["date"].dt.date).drop(columns=["extra_litres", "run_start"])
            st.dataframe(table, hide_index=True, column_config={
                "date": "Date", "actual": st.column_config.NumberColumn("Actual (L)", format="%,.0f"),
                "expected": st.column_config.NumberColumn("Expected (L)", format="%,.0f"),
                "difference_pct": st.column_config.NumberColumn("Difference", format="%+.0f%%"),
                "risk": "Risk", "pattern": "Pattern", "methods": "Checks", "reason": "Reason", "action": "What to do", "check": "What you found"})
            st.download_button("Download the warnings", table.to_csv(index=False), "aquawatch_warnings.csv", "text/csv")
    cleared = int(records["leak_check"].eq(NOT_A_LEAK).sum())
    if cleared:
        st.markdown(f"You marked {cleared} day{'s' if cleared > 1 else ''} as not a leak. {'They count' if cleared > 1 else 'It counts'} as normal use.")
        if st.button("Undo those marks", key="undo_checks"):
            restored = records.copy()
            restored.loc[restored["leak_check"].eq(NOT_A_LEAK), "leak_check"] = None
            state.set_records(restored)
            st.rerun()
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
    drips = drip_days(hourly)
    if not runs and len(drips) >= 2:
        st.warning(f"**Water stopped for only one hour on {len(drips)} days**, most recently {drips[-1]:%d %b %Y}. "
                   "A slow drip can look like this. Confirm it with the overnight meter test.")
    elif not runs:
        st.success("Water stopped for a while on most days. There is no sign of a constant leak in these readings.")
    for run in runs:
        st.warning(f"**Water flowed in every hour for {run.hours} hours**, from {run.start:%d %b %H:%M} to {run.end:%d %b %H:%M}. "
                   f"The steady part is at least {run.min_litres_per_hour:.1f} L an hour, about {fmt_litres(run.litres_per_day)} a day. "
                   "This is a possible leak, not a confirmed one. Do the overnight meter test and check toilets first.")


RESULTS = {
    "small": ("a small leak", "Usually a dripping tap or a toilet valve that does not seal. Dry the back of the toilet bowl and lay "
              "tissue on it: if it gets wet, the valve leaks."),
    "medium": ("a clear leak", "Often a toilet or a tank float valve. Close the valve to each one in turn and repeat the test. When the "
               "meter stops, you have found it."),
    "large": ("a large leak", "This can be a damaged pipe. Close the main valve if you can, look for damp patches, and call a plumber today."),
}


def _meter_test() -> None:
    st.markdown("The surest check you can do yourself, and it finds drips that daily totals miss. Read the meter at bedtime, use **no water** "
                "overnight, and read it again before anyone opens a tap. Close the inlet to an overhead tank first, because a filling "
                "tank also moves the meter.")
    with st.form("meter_test"):
        a, b = st.columns(2)
        first = a.number_input("Bedtime reading, in kilolitres", 0.0, None, None, format="%.4f", key="test_first")
        second = b.number_input("Morning reading, in kilolitres", 0.0, None, None, format="%.4f", key="test_second")
        hours = a.number_input("Hours between the readings", 0.5, 72.0, 7.0, 0.5, key="test_hours")
        step = b.selectbox("Smallest step your meter shows", [0.1, 1.0, 10.0], 1, format_func=lambda v: f"{v:g} L", key="test_step",
                           help="Most household meters show single litres on the last red digit or a small dial.")
        if not st.form_submit_button("Check the result", type="primary"):
            return
    try:
        if first is None or second is None:
            raise MeterTestError("Enter both readings.")
        test = run_meter_test(first, second, hours, step)
    except MeterTestError as problem:
        st.error(str(problem))
        return
    if test.size == "none":
        st.success(f"**The meter did not move.** Any leak is smaller than about {test.smallest_visible:.2g} L an hour, "
                   f"or {fmt_litres(test.smallest_visible * 24)} a day.")
        return
    name, advice = RESULTS[test.size]
    st.warning(f"**The meter moved by {test.litres:g} L in {test.hours:g} hours**, which points to {name}: about "
               f"{test.litres_per_hour:.1f} L an hour, or {fmt_litres(test.litres_per_day)} a day. "
               "If someone used water in that time, repeat the test.")
    st.markdown(f"**What to do.** {advice}")


def render() -> None:
    state.page_header("Unusual use", "Days when you used much more water than your own recent pattern.")
    st.markdown("A warning is a **possible** leak indicator. Guests, cleaning and gardening can look the same. "
                "Only an inspection or a meter test can confirm a leak.")
    daily, night, hourly = st.tabs(["Daily records", "Overnight meter test", "Hourly readings"], key="unusual_tabs")
    with daily:
        _daily()
    with night:
        _meter_test()
    with hourly:
        _hourly()

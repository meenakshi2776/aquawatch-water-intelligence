import datetime as dt

import pandas as pd
import streamlit as st

from src import visualizations as viz
from src.consumption_tracker import (
    RecordError, add_meter_period, add_record, delete_records, meter_period, monthly_summary, update_record,
    usage_from_meter, weekly_summary,
)
from src.utils import PROPERTY_TYPES, UNITS, fmt_litres, fmt_pct, from_litres, to_litres

from . import state
from .overview import MONTH_COLUMNS

BY_AMOUNT, BY_METER = "I know the amount used", "I read my water meter"


def _last(column: str, default):
    known = state.own_records()[column].dropna()
    return known.iloc[-1] if len(known) else default


def _details(prefix: str, occupants: int, kind: str, notes: str = "") -> tuple[int, str, str]:
    a, b = st.columns(2)
    people = a.number_input("Occupants", 1, 5000, int(occupants), key=f"{prefix}_occupants",
                            help="People who used water that day. Guests count.")
    kind = b.selectbox("Property type", PROPERTY_TYPES, PROPERTY_TYPES.index(kind) if kind in PROPERTY_TYPES else 0,
                       key=f"{prefix}_type")
    return people, kind, st.text_input("Notes (optional)", notes, max_chars=200, key=f"{prefix}_notes")


def _add() -> None:
    if st.session_state.sample:
        st.caption("Adding a record closes the example and starts your own records.")
    way = st.radio("How do you want to enter it?", [BY_AMOUNT, BY_METER], horizontal=True, key="add_way")
    own = state.own_records()
    occupants, kind = _last("occupants", 4), _last("property_type", "Apartment")
    with st.form("add_form", border=True):
        if way == BY_AMOUNT:
            a, b, c = st.columns([2, 2, 2])
            day = a.date_input("Date", state.today(), max_value=state.today(), format="DD/MM/YYYY", key="add_date")
            amount = b.number_input("Water used", 0.0, None, None, key="add_amount", placeholder="For example 450")
            unit = c.selectbox("Unit", UNITS, key="add_unit")
            meter = st.number_input("Meter reading in kilolitres (optional)", 0.0, None, None, format="%.3f", key="add_meter")
        else:
            a, b = st.columns(2)
            day = a.date_input("Date of this reading", state.today(), max_value=state.today(), format="DD/MM/YYYY", key="meter_date")
            meter = b.number_input("This reading, in kilolitres", 0.0, None, None, format="%.3f", key="meter_now")
            has_previous = own["meter_reading_kl"].notna().any()
            if has_previous:
                st.caption("The use is worked out from your last saved reading. Fill in the two boxes below only to compare with a different one.")
            c, d = st.columns(2)
            before_day = c.date_input("Date of the previous reading", None if has_previous else state.today() - dt.timedelta(days=1),
                                      max_value=state.today(), format="DD/MM/YYYY", key="meter_before_date")
            before = d.number_input("Previous reading, in kilolitres", 0.0, None, None, format="%.3f", key="meter_before")
        people, kind, notes = _details("add", occupants, kind)
        replace = st.checkbox("Replace any record already saved for that date", key="add_replace")
        submitted = st.form_submit_button("Save record", type="primary")
    if way == BY_METER:
        st.caption("If several days have passed since the previous reading, the use is spread evenly over them and each day "
                   "is noted as an average. Short spikes cannot be seen in averaged days.")
    if not submitted:
        return
    try:
        if way == BY_AMOUNT:
            if amount is None:
                raise RecordError("Enter the amount of water used.")
            litres = to_litres(amount, unit)
            new = add_record(own, day, litres, people, kind, meter, notes, replace)
            message = f"Saved {fmt_litres(litres)} for {day:%d %b %Y}."
        else:
            if meter is None:
                raise RecordError("Enter the meter reading.")
            if before is not None and before_day is not None:
                period = meter_period(before_day, before, day, meter)
            else:
                period = usage_from_meter(own, day, meter)
            new = add_meter_period(own, period, meter, people, kind, notes, replace)
            message = f"Saved {fmt_litres(period.total_litres)} over {period.days} day{'s' if period.days > 1 else ''}."
    except RecordError as problem:
        st.error(str(problem))
        return
    state.set_records(new)
    state.flash(message)
    st.rerun()


def _edit() -> None:
    records = state.records()
    if st.session_state.sample:
        st.info("Example data cannot be edited. Add or upload your own records to change them.")
        return
    if records.empty:
        st.markdown("Nothing to edit yet. Add your first record in the Add tab.")
        return
    days = [d.date() for d in records["date"].iloc[::-1]]
    chosen = st.selectbox("Record to change", days, format_func=lambda d: f"{d:%a %d %b %Y}", key="edit_pick")
    row = records[records["date"] == pd.Timestamp(chosen)].iloc[0]
    tag = f"edit_{chosen}_{st.session_state.version}"
    with st.form("edit_form"):
        a, b, c = st.columns(3)
        day = a.date_input("Date", chosen, max_value=max(state.today(), chosen), format="DD/MM/YYYY", key=f"{tag}_date")
        amount = b.number_input("Water used", 0.0, None, float(row["litres"]), key=f"{tag}_amount")
        unit = c.selectbox("Unit", UNITS, key=f"{tag}_unit")
        meter = st.number_input("Meter reading in kilolitres (optional)", 0.0, None,
                                None if pd.isna(row["meter_reading_kl"]) else float(row["meter_reading_kl"]),
                                format="%.3f", key=f"{tag}_meter")
        people, kind, notes = _details(tag, 1 if pd.isna(row["occupants"]) else row["occupants"],
                                       row["property_type"] or "Other", row["notes"] or "")
        save, remove = st.columns(2)
        saved = save.form_submit_button("Save changes", type="primary")
        removed = remove.form_submit_button("Delete this record")
    try:
        if saved:
            state.set_records(update_record(records, chosen, day, to_litres(amount, unit), occupants=people,
                                            property_type=kind, meter_reading_kl=meter, notes=notes))
            state.flash(f"Changes saved for {day:%d %b %Y}.")
            st.rerun()
        if removed:
            state.set_records(delete_records(records, [chosen]))
            state.flash(f"Deleted the record for {chosen:%d %b %Y}.")
            st.rerun()
    except RecordError as problem:
        st.error(str(problem))


def _history() -> None:
    records = state.records()
    if records.empty:
        st.markdown("Your daily, weekly and monthly totals appear here once you add records.")
        return
    view = st.segmented_control("Show", ["Daily", "Weekly", "Monthly"], default="Daily", key="history_view") or "Daily"
    if view == "Daily":
        unit = st.radio("Unit", UNITS, horizontal=True, key="history_unit")
        table = records.iloc[::-1].copy()
        table["amount"] = table["litres"].map(lambda v: from_litres(v, unit))
        table["per_person"] = table["litres"] / table["occupants"]
        st.dataframe(table[["date", "amount", "per_person", "meter_reading_kl", "occupants", "property_type", "notes"]],
                     hide_index=True, height=420, column_config={
                         "date": st.column_config.DateColumn("Date", format="DD MMM YYYY"),
                         "amount": st.column_config.NumberColumn(unit.capitalize(), format="%,.0f" if unit == "litres" else "%.3f"),
                         "per_person": st.column_config.NumberColumn("Litres per person", format="%,.0f"),
                         "meter_reading_kl": st.column_config.NumberColumn("Meter (kL)", format="%.3f"),
                         "occupants": st.column_config.NumberColumn("Occupants", format="%d"),
                         "property_type": "Property", "notes": "Notes"})
        return
    if view == "Weekly":
        table = weekly_summary(records)
        state.plot(viz.period_bars(table, "week"), "weekly")
        shown = table.assign(start=table["start"].dt.strftime("%d %b %Y")).drop(columns="days_in_period")
        st.dataframe(shown.iloc[::-1], hide_index=True, column_config={**MONTH_COLUMNS, "start": "Week starting"})
        return
    table = monthly_summary(records)
    if table["per_person"].notna().any():
        st.markdown("**Litres per person, per day**")
        state.plot(viz.per_person_bars(table), "per_person")
    shown = table.assign(start=table["start"].dt.strftime("%b %Y"), change=table["change_pct"].map(fmt_pct))
    st.dataframe(shown.drop(columns=["days_in_period", "change_pct"]).iloc[::-1], hide_index=True, column_config=MONTH_COLUMNS)
    st.caption("Months are compared by average daily use, so a month with missing days is not mistaken for a saving.")


def render() -> None:
    state.page_header("My records", "Add what you used each day, correct mistakes, and look back over time.")
    add, edit, history = st.tabs(["Add", "Edit or delete", "History"], key="records_tabs")
    with add:
        _add()
    with edit:
        _edit()
    with history:
        _history()

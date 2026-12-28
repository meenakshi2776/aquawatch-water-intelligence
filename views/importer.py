import streamlit as st

from src.consumption_tracker import merge_records
from src.data_loader import TEMPLATE, FileProblem, read_csv_bytes, records_to_csv
from src.data_validation import (
    DATE_FORMATS, DUPLICATE_POLICIES, MISSING_POLICIES, ambiguous_dates, guess_date_format, normalise_columns,
    validate_records,
)
from src.utils import UNITS

from . import state


def render() -> None:
    state.page_header("Upload CSV", "Bring in records you already keep. You see every problem and a preview before anything is saved.")
    left, right = st.columns([3, 2], gap="large")
    with left:
        upload = st.file_uploader("CSV file with one row per day", type="csv", key="csv_upload")
    with right:
        st.markdown("**Columns**  \n`date` and `consumption` are required. `unit`, `meter_reading`, `occupants`, "
                    "`property_type` and `notes` are optional.")
        st.download_button("Download the template", TEMPLATE, "aquawatch_template.csv", "text/csv", icon=":material/download:")
    if upload is None:
        return

    try:
        raw = read_csv_bytes(upload.getvalue())
    except FileProblem as problem:
        st.error(str(problem))
        return

    st.header("How to read the file")
    dates = normalise_columns(raw).get("date")
    has_dates = dates is not None and dates.ndim == 1
    guess = guess_date_format(dates) if has_dates else next(iter(DATE_FORMATS))
    a, b = st.columns(2)
    names = list(DATE_FORMATS)
    fmt = a.selectbox("Dates are written as", names, names.index(guess), key=f"fmt_{upload.file_id}")
    unit = b.selectbox("Unit when a row does not say", UNITS, key="csv_unit")
    missing = a.selectbox("If consumption is missing", MISSING_POLICIES, key="csv_missing")
    duplicates = b.selectbox("If a date has two different values", DUPLICATE_POLICIES, key="csv_duplicates")
    if has_dates and ambiguous_dates(dates) and not fmt.startswith("Year"):
        st.warning("These dates could be day-first or month-first. Check that the preview shows the right months.")

    result = validate_records(raw, fmt, unit, missing, duplicates, today=state.today())
    st.header("What we found")
    if result.fatal:
        st.error(result.fatal)
    else:
        errors, warnings = result.count("error"), result.count("warning")
        summary = f"**{len(result.records):,} day{'s' if len(result.records) != 1 else ''} ready to import** from {result.rows_read:,} rows."
        if errors or warnings:
            if errors:
                summary += f" {errors} problem{'s' if errors != 1 else ''} caused rows to be left out."
            if warnings:
                summary += f" {warnings} thing{'s' if warnings != 1 else ''} to check."
            st.warning(summary)
        else:
            st.success(summary + " No problems found.")
    if result.issues:
        st.dataframe(result.issues_table(), hide_index=True, width="stretch",
                     column_config={"Row": st.column_config.NumberColumn("Row", format="%d", help="Row 1 is the header")})
    if not result.ok:
        return

    st.header("Preview")
    preview = result.records
    st.dataframe(preview.head(200), hide_index=True, height=280, column_config={
        "date": st.column_config.DateColumn("Date", format="DD MMM YYYY"),
        "litres": st.column_config.NumberColumn("Litres", format="%,.0f"),
        "meter_reading_kl": st.column_config.NumberColumn("Meter (kL)", format="%.3f"),
        "occupants": st.column_config.NumberColumn("Occupants", format="%d"),
        "property_type": "Property", "notes": "Notes"})
    if len(preview) > 200:
        st.caption(f"Showing the first 200 of {len(preview):,} days.")

    own = state.own_records()
    _, clashes = merge_records(own, preview, overwrite=False)
    overwrite = False
    if clashes:
        overwrite = st.radio(f"{clashes} of these dates already have a record", ["Keep my existing records", "Replace them with the file"],
                             key="csv_clash").startswith("Replace")
    a, b = st.columns(2)
    if a.button("Import these records", type="primary", width="stretch", key="csv_import"):
        merged, _ = merge_records(own, preview, overwrite)
        added = len(merged) - len(own)
        state.set_records(merged)
        replaced = f" and replaced {clashes}" if overwrite else ""
        state.flash(f"Added {added:,} days{replaced}. You now have {len(merged):,} days of records.")
        st.switch_page(state.PAGES["overview"])
    b.download_button("Download the cleaned CSV", records_to_csv(preview), "aquawatch_cleaned.csv", "text/csv",
                      width="stretch", icon=":material/download:")

"""Session state, shared page elements and results cached for the current visitor only.

Results are kept in the visitor's own session rather than in st.cache_data, so one
person's water records are never held in a cache shared by the whole server.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from src import anomaly_detection, forecasting
from src.billing import Tariff
from src.data_loader import SAMPLES, load_sample, load_saved, save_records, storage_path
from src.data_validation import empty_records
from src.household_estimator import Household, UseRates
from src.visualizations import MUTED, REGISTER_CSS

PLOT = {"displayModeBar": False, "responsive": True}
PAGES: dict[str, object] = {}

CSS = REGISTER_CSS + f"""
.block-container{{max-width:1120px;padding-top:3.2rem}}
h1{{font-size:2rem!important;font-weight:750!important;letter-spacing:-.01em}}
h2{{font-size:1.35rem!important;font-weight:700!important;padding-top:1.2rem!important}}
h3{{font-size:1.1rem!important;font-weight:700!important}}
.aw-facts{{display:grid;grid-template-columns:1fr auto;margin:0!important;padding:0!important;border-top:1px solid #c9d5da}}
.aw-facts dt,.aw-facts dd{{padding:.5rem 0!important;margin:0!important;border-bottom:1px solid #dfe7ea}}
.aw-facts dt small{{display:block;color:{MUTED};font-size:.86rem;line-height:1.3}}
.aw-facts dd{{font-weight:700;font-size:1.15rem;text-align:right;padding-left:1rem!important;font-variant-numeric:tabular-nums}}
"""


def init() -> None:
    ss = st.session_state
    if "records" not in ss:
        path = storage_path()
        ss.records = load_saved(path) if path else empty_records()
        ss.version, ss.sample, ss.memo, ss.own = 0, None, {}, empty_records()
        ss.tariff, ss.household, ss.rates = None, Household(), UseRates()
        ss.household_saved = False
        ss.sensitivity = "Balanced"


def today() -> dt.date:
    """Today in the visitor's time zone; the server may be on another date."""
    try:
        return dt.datetime.now(ZoneInfo(st.context.timezone)).date()
    except Exception:  # no browser time zone, e.g. in tests
        return dt.date.today()


def records() -> pd.DataFrame:
    return st.session_state.records


def set_records(new: pd.DataFrame, sample: str | None = None) -> None:
    ss = st.session_state
    ss.records, ss.sample, ss.memo = new, sample, {}
    ss.version += 1
    path = storage_path()
    if path and sample is None:
        save_records(path, new)


def own_records() -> pd.DataFrame:
    """Records to add to: example data is never mixed with the visitor's own."""
    return st.session_state.own if st.session_state.sample else records()


def open_sample(key: str) -> None:
    st.session_state.own = own_records()
    set_records(load_sample(key), sample=key)


def close_sample() -> None:
    set_records(st.session_state.own)


def _memo(name: str, compute: Callable[[], object]) -> object:
    memo = st.session_state.memo
    if name not in memo:
        memo[name] = compute()
    return memo[name]


def analysis() -> pd.DataFrame:
    return _memo("analysis", lambda: anomaly_detection.analyse(records(), settings()))


def settings() -> anomaly_detection.DetectorSettings:
    return anomaly_detection.SENSITIVITY[st.session_state.sensitivity]


def alerts() -> pd.DataFrame:
    return _memo("alerts", lambda: anomaly_detection.detect_anomalies(records(), settings()))


def forecast() -> forecasting.Forecast | None:
    if "forecast" not in st.session_state.memo:
        with st.spinner("Testing forecasting methods on your records"):
            return _memo("forecast", lambda: forecasting.forecast(records()))
    return st.session_state.memo["forecast"]


def tariff() -> Tariff | None:
    return st.session_state.tariff


def flash(message: str) -> None:
    st.session_state.flash = message


def page_header(title: str, intro: str) -> None:
    st.title(title)
    st.markdown(intro)
    place = st.container()  # always present, so the page below keeps its tabs when the message goes away
    if message := st.session_state.pop("flash", None):
        place.success(message)
    if key := st.session_state.sample:
        st.info(f"You are looking at example data: **{SAMPLES[key]['label']}**. {SAMPLES[key]['about']}")


def need_records(minimum: int = 1, purpose: str = "see this page") -> bool:
    """Show what to do next when there are too few records. True when the page can continue."""
    have = len(records())
    if have >= minimum:
        return True
    if have:
        st.warning(f"You have {have} day{'s' if have > 1 else ''} of records. At least {minimum} are needed to {purpose}.")
    else:
        st.markdown(f"**No records yet.** Add your own to {purpose}, or open an example.")
    start_options()
    return False


def start_options() -> None:
    left, right = st.columns(2)
    with left:
        st.page_link(PAGES["records"], label="Add a daily record", icon=":material/edit_note:")
        st.page_link(PAGES["import"], label="Upload a CSV file", icon=":material/upload_file:")
    with right:
        for key, info in SAMPLES.items():
            st.button(f"Open example: {info['label']}", key=f"open_{key}", on_click=open_sample, args=(key,))


def facts(rows: list[tuple[str, str, str]]) -> None:
    """A plain list of figures: label, value and a short explanation. Text must be trusted."""
    body = "".join(f"<dt>{label}<small>{note}</small></dt><dd>{value}</dd>" for label, value, note in rows)
    st.html(f'<dl class="aw-facts">{body}</dl>')


def plot(fig, key: str) -> None:
    st.plotly_chart(fig, width="stretch", config=PLOT, key=key, theme=None)

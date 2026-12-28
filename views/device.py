"""Keep records in the visitor's own browser (localStorage), so a refresh or restart does not lose them.

Nothing is stored on the server. The browser sends the saved text back when the page opens.
"""

from __future__ import annotations

import streamlit as st

from src.backup import pack, unpack
from src.consumption_tracker import merge_records
from src.data_loader import storage_path

_JS = """
const KEY = "aquawatch.v1", OFF = "aquawatch.off";
export default function ({ data, setTriggerValue }) {
  try {
    if (data.mode === "load") setTriggerValue("loaded", localStorage.getItem(OFF) ? '{"off": true}' : localStorage.getItem(KEY) || "{}");
    else if (data.mode === "save") { localStorage.removeItem(OFF); localStorage.setItem(KEY, data.text); }
    else if (data.mode === "forget") { localStorage.removeItem(OFF); localStorage.removeItem(KEY); }
    else if (data.mode === "off") { localStorage.removeItem(KEY); localStorage.setItem(OFF, "1"); }
  } catch (e) {
    setTriggerValue(data.mode === "load" ? "loaded" : "failed", data.mode === "load" ? "{}" : String(e.name));
  }
}
"""


@st.cache_resource
def _component():
    return st.components.v2.component("aquawatch_device", js=_JS)


def active() -> bool:
    return storage_path() is None


def sync() -> None:
    """Run once per page view: load on arrival, then save whenever something changed."""
    ss = st.session_state
    if not active():
        return
    ss.setdefault("remember", True)
    ss.setdefault("device_ready", False)
    if not ss.device_ready:
        data = {"mode": "load"}
    elif not ss.remember:
        data = {"mode": "off"}
    elif ss.sample:  # never store example data, and leave earlier records alone
        data = {"mode": "wait"}
    else:
        home, rates = (ss.household, ss.rates) if ss.household_saved else (None, None)
        if len(ss.records) or ss.tariff or home:
            data = {"mode": "save", "text": pack(ss.records, ss.tariff, home, rates)}
        else:
            data = {"mode": "forget"}
    result = _component()(data=data, key="device", on_loaded_change=lambda: None, on_failed_change=lambda: None)
    if result.failed:
        st.sidebar.warning("This browser refused to save your records. Download a copy instead.")
    if not ss.device_ready and result.loaded is not None:
        ss.device_ready = True
        _restore(result.loaded)
        st.rerun()


def _restore(text: str) -> None:
    ss = st.session_state
    if text == '{"off": true}':
        ss.remember = False
        return
    saved = unpack(text)
    if saved is None:
        return
    if len(saved.records) and not ss.sample:
        merged, _ = merge_records(saved.records, ss.records, overwrite=True) if len(ss.records) else (saved.records, 0)
        ss.records, ss.memo = merged, {}
        ss.version += 1
    ss.tariff = ss.tariff or saved.tariff
    if saved.household and not ss.household_saved:
        ss.household, ss.rates, ss.household_saved = saved.household, saved.rates, True

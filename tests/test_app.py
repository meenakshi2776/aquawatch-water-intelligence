"""Run every page the way a visitor would, without a browser."""

import datetime as dt

import pytest
from streamlit.testing.v1 import AppTest

from src.data_loader import ROOT, load_sample
from src.data_validation import empty_records

PAGES = ["overview", "records", "importer", "unusual", "forecast", "bill", "household", "advice", "about"]

SCRIPT = """
import streamlit as st
from views import state, {page} as page
from src.data_loader import load_sample
state.init()
if "loaded" not in st.session_state:
    st.session_state.loaded = True
    {setup}
st.page_link = lambda *a, **k: None   # links need the full app
state.PAGES.update(dict.fromkeys(["records", "import", "unusual", "household", "advice", "overview"]))
page.render()
"""


def open_page(page, setup="pass"):
    app = AppTest.from_string(SCRIPT.format(page=page, setup=setup), default_timeout=60).run()
    assert not app.exception, app.exception
    return app


def button(app, label):
    return next(b for b in app.button if b.label == label)


@pytest.mark.parametrize("setup", ["pass", "state.open_sample('synthetic')", "state.open_sample('naples')",
                                   "state.set_records(load_sample('synthetic').head(5))",
                                   "state.set_records(load_sample('synthetic').head(20))"])
@pytest.mark.parametrize("page", PAGES)
def test_every_page_opens_with_any_amount_of_data(page, setup):
    open_page(page, setup)


def test_full_app_opens_an_example():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception and app.title[0].value == "Know where your water goes"
    app.button(key="open_synthetic").click().run()
    assert not app.exception and app.title[0].value == "Overview"
    assert "synthetic" in app.info[0].value


def test_add_edit_delete_a_record():
    app = open_page("records")
    app.number_input(key="add_amount").set_value(0.45)
    app.selectbox(key="add_unit").set_value("kilolitres")
    button(app, "Save record").click().run()
    assert app.session_state.records["litres"].tolist() == [450]
    amount = next(n for n in app.number_input if n.key.startswith("edit_") and n.key.endswith("_amount"))
    amount.set_value(500.0)
    button(app, "Save changes").click().run()
    assert app.session_state.records["litres"].tolist() == [500]
    button(app, "Delete this record").click().run()
    assert app.session_state.records.empty and not app.exception


def test_add_from_meter_and_reject_duplicates():
    app = open_page("records")
    app.radio(key="add_way").set_value("I read my water meter").run()
    app.number_input(key="meter_now").set_value(101.0)
    app.number_input(key="meter_before").set_value(100.4)
    button(app, "Save record").click().run()
    assert app.session_state.records["litres"].tolist() == [pytest.approx(600)]
    app.number_input(key="meter_now").set_value(101.0)
    app.number_input(key="meter_before").set_value(100.4)
    button(app, "Save record").click().run()
    assert "already a record" in app.error[0].value


def test_own_records_replace_the_example():
    app = open_page("records", "state.open_sample('synthetic')")
    app.number_input(key="add_amount").set_value(300.0)
    button(app, "Save record").click().run()
    assert len(app.session_state.records) == 1 and app.session_state.sample is None


def test_csv_upload_preview_and_import():
    app = open_page("importer")
    text = "date,consumption,unit\n2026-01-01,0.4,kilolitres\n2026-01-02,bad,litres\n2026-01-03,420,litres\n"
    app.file_uploader[0].set_value(("use.csv", text.encode(), "text/csv")).run()
    assert not app.exception
    assert "2 days ready to import" in app.warning[0].value
    assert app.session_state.records.empty  # nothing saved before the user confirms


def test_flat_and_slab_tariffs():
    app = open_page("bill")
    app.number_input(key="flat_rate").set_value(20.0)
    app.number_input(key="fixed").set_value(100.0)
    button(app, "Save tariff").click().run()
    assert app.session_state.tariff.slabs[0].rate == 20
    assert any("₹400.00" in h.proto.body for h in app.get("html"))  # 15 kL at 20, plus 100


def test_household_form_updates_the_estimate():
    app = open_page("household")
    app.number_input(key="hh_occupants").set_value(8)
    button(app, "Update the estimate").click().run()
    assert app.session_state.household.occupants == 8 and app.session_state.household_saved


def test_local_storage_keeps_records(tmp_path, monkeypatch):
    monkeypatch.setenv("AQUAWATCH_DB_PATH", str(tmp_path / "me.db"))
    app = open_page("records")
    app.date_input(key="add_date").set_value(dt.date(2026, 1, 5))
    app.number_input(key="add_amount").set_value(321.0)
    button(app, "Save record").click().run()
    assert open_page("records").session_state.records["litres"].tolist() == [321]


def test_samples_are_labelled():
    assert set(load_sample("synthetic")["notes"]) == {"Synthetic"}
    assert empty_records().empty


def test_example_does_not_replace_own_records():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.session_state.records = load_sample("synthetic").head(3)
    app.run()
    app.session_state.own = app.session_state.records
    app.session_state.records, app.session_state.sample = load_sample("naples"), "naples"
    app.run()
    app.button(key="close_example").click().run()
    assert len(app.session_state.records) == 3 and app.session_state.sample is None and not app.exception


def test_overnight_meter_test_form():
    app = open_page("unusual")
    app.number_input(key="test_first").set_value(100.0)
    app.number_input(key="test_second").set_value(100.014)
    button(app, "Check the result").click().run()
    assert "2.0 L an hour" in app.warning[-1].value


def test_marking_a_warning_in_the_app():
    app = open_page("unusual", "state.set_records(load_sample('synthetic'))")
    before = len(app.session_state.memo["alerts"])
    radio = next(r for r in app.radio if r.key.startswith("check_"))
    radio.set_value("Not a leak").run()
    assert not app.exception
    assert app.session_state.records["leak_check"].eq("Not a leak").sum() >= 1
    assert len(app.session_state.memo["alerts"]) < before

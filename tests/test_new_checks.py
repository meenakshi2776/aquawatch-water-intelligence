"""Meter test, warning feedback, sensitivity, slow leaks and the device copy."""

import json

import numpy as np
import pandas as pd
import pytest

from src.anomaly_detection import SENSITIVITY, analyse, detect_anomalies, drip_days, mark_run
from src.backup import pack, unpack
from src.billing import Slab, Tariff
from src.consumption_tracker import update_record
from src.data_loader import load_sample, load_saved, read_csv_bytes, records_to_csv, save_records
from src.data_validation import validate_records
from src.household_estimator import Household, UseRates
from src.meter_test import MeterTestError, run_meter_test
from src.utils import LEAK, NOT_A_LEAK


@pytest.mark.parametrize("moved, size", [(0, "none"), (0.004, "small"), (0.03, "medium"), (0.2, "large")])
def test_meter_test_sizes(moved, size):
    assert run_meter_test(100, 100 + moved, 8).size == size


def test_meter_test_numbers_and_limits():
    t = run_meter_test(100, 100.016, 8)
    assert t.litres == 16 and t.litres_per_hour == 2 and t.litres_per_day == 48 and t.smallest_visible == 0.125
    for bad in ((100, 99, 8), (100, 101, 0.1), (100, 101, 100)):
        with pytest.raises(MeterTestError):
            run_meter_test(*bad)


def test_slow_leak_too_small_for_daily_checks(make_records):
    rng = np.random.default_rng(4)
    litres = rng.normal(500, 25, 120)
    litres[90:] += 50
    clean = litres.copy()
    clean[90:] -= 50
    assert detect_anomalies(make_records(clean)).empty
    alerts = detect_anomalies(make_records(litres))
    assert len(alerts) and (alerts["date"] >= "2026-04-01").all() and "Slow rise" in set(alerts["pattern"])


def test_weekly_laundry_day_is_not_unusual(make_records):
    dates = pd.date_range("2026-01-01", periods=120)
    litres = np.where(dates.dayofweek == 6, 750, 400) + np.random.default_rng(0).normal(0, 15, 120)
    flagged = analyse(make_records(litres))["flagged"]
    assert not flagged.iloc[42:].any()


def test_marking_not_a_leak_teaches_the_baseline(make_records, steady):
    steady[30:36] = 800
    records = make_records(steady)
    alerts = detect_anomalies(records)
    assert len(alerts) == 6 and alerts["run_start"].nunique() == 1
    cleared = mark_run(records, alerts, alerts["run_start"].iloc[0], NOT_A_LEAK)
    assert cleared["leak_check"].eq(NOT_A_LEAK).sum() == 6 and records["leak_check"].isna().all()
    assert detect_anomalies(cleared).empty


def test_a_confirmed_leak_stays_listed(make_records, steady):
    records = make_records(steady)
    records.loc[40, "leak_check"] = LEAK
    alerts = detect_anomalies(records)
    assert list(alerts["check"]) == [LEAK]


def test_sensitivity_orders_the_number_of_warnings():
    r = load_sample("naples")
    few, mid, many = (len(detect_anomalies(r, s)) for s in SENSITIVITY.values())
    assert few <= mid <= many and few < many


def test_drip_days():
    s = pd.Series(1.0, index=pd.date_range("2026-01-01", periods=72, freq="h"))
    s.iloc[[5, 30, 31]] = 0
    assert drip_days(s) == [pd.Timestamp("2026-01-01")]


def test_what_was_found_survives_edit_export_and_storage(make_records, tmp_path):
    r = make_records([400, 500])
    r.loc[1, "leak_check"] = LEAK
    day = r["date"].iloc[1].date()
    assert update_record(r, day, day, 450)["leak_check"].iloc[1] == LEAK
    again = validate_records(read_csv_bytes(records_to_csv(r).encode())).records
    assert again["leak_check"].tolist()[1] == LEAK
    save_records(tmp_path / "a.db", r)
    assert load_saved(tmp_path / "a.db")["leak_check"].tolist()[1] == LEAK


def test_device_copy_round_trip():
    r = load_sample("synthetic")
    tariff = Tariff((Slab(10, 5), Slab(None, 9)), fixed_per_month=20)
    home, rates = Household(occupants=3), UseRates(toilet_flush_l=9)
    back = unpack(pack(r, tariff, home, rates))
    pd.testing.assert_frame_equal(back.records, r)
    assert (back.tariff, back.household, back.rates) == (tariff, home, rates)


@pytest.mark.parametrize("text", ["", "{}", "nonsense", "[]", '{"format": 99}', '{"format": 1, "records": 5}'])
def test_unusable_device_copy_is_ignored(text):
    assert unpack(text) is None


def test_damaged_setting_does_not_lose_records():
    data = json.loads(pack(load_sample("synthetic"), Tariff.flat(5), Household(), UseRates()))
    data["tariff"]["slabs"], data["household"]["occupants"] = [{"rate": "x"}], -1
    back = unpack(json.dumps(data))
    assert len(back.records) == 330 and back.tariff is None and back.household is None

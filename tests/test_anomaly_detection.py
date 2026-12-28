import numpy as np
import pandas as pd
import pytest

from src.anomaly_detection import ALERT_COLUMNS, RISK_LEVELS, analyse, detect_anomalies, detect_continuous_flow, parse_hourly
from src.data_loader import SAMPLE_DIR, load_sample
from src.preprocessing import synthetic_hourly


def test_spike_is_found_and_explained(make_records, steady):
    steady[50] = 1100
    alerts = detect_anomalies(make_records(steady))
    top = alerts[alerts["date"] == pd.Timestamp("2026-02-20")].iloc[0]
    assert top["actual"] == 1100 and top["expected"] == pytest.approx(400, abs=20)
    assert top["difference_pct"] == pytest.approx((1100 / top["expected"] - 1) * 100)
    assert top["risk"] == "High" and top["action"] and "1,100 L" in top["reason"]


def test_steady_use_gives_no_warnings(make_records):
    assert detect_anomalies(make_records([400] * 100)).empty
    wave = 400 + 30 * np.sin(np.arange(100))
    assert detect_anomalies(make_records(wave)).empty


def test_short_history_and_empty(make_records):
    assert detect_anomalies(make_records([100] * 13 + [5000])).empty
    out = detect_anomalies(make_records([]))
    assert out.empty and list(out.columns) == ALERT_COLUMNS


def test_slow_leak_is_found_by_the_weekly_check(make_records, steady):
    steady[45:] += 95
    alerts = detect_anomalies(make_records(steady))
    assert len(alerts) and alerts["methods"].str.contains("Seven-day average").any()


def test_expected_use_ignores_later_days(make_records, steady):
    before = analyse(make_records(steady))["expected"]
    changed = steady.copy()
    changed[40:] = 3000
    after = analyse(make_records(changed))["expected"]
    pd.testing.assert_series_equal(before.iloc[:41], after.iloc[:41])


def test_guests_are_not_a_leak_when_occupants_are_recorded(make_records, steady):
    people = np.full(60, 4)
    steady[50:53] *= 2
    people[50:53] = 8
    assert not detect_anomalies(make_records(steady))["date"].empty
    assert detect_anomalies(make_records(steady, occupants=people)).empty


def test_a_lasting_change_becomes_the_new_normal(make_records):
    rng = np.random.default_rng(0)
    litres = np.r_[rng.normal(400, 20, 40), rng.normal(800, 20, 60)]
    flagged = analyse(make_records(litres))["flagged"]
    assert flagged.iloc[40:55].all() and not flagged.iloc[-20:].any()


def test_wording_never_claims_a_confirmed_leak():
    alerts = detect_anomalies(load_sample("synthetic"))
    assert set(alerts["risk"]) <= set(RISK_LEVELS)
    text = " ".join(alerts["reason"]).lower()
    assert "you have a leak" not in text and ("possible" in text or "may be" in text)


def test_every_leak_added_to_the_sample_home_is_found():
    truth = pd.read_csv(SAMPLE_DIR / "synthetic_household_leaks.csv", parse_dates=["date"])
    found = set(detect_anomalies(load_sample("synthetic"))["date"])
    for _, days in truth.groupby("event"):
        assert found & set(days["date"])


def test_continuous_flow():
    leak = detect_continuous_flow(synthetic_hourly()["litres"])
    assert len(leak) == 1 and leak[0].hours > 100
    assert leak[0].min_litres_per_hour == pytest.approx(9, abs=1)
    assert detect_continuous_flow(synthetic_hourly(leak_day=None)["litres"]) == []


def test_missing_hour_breaks_a_run():
    s = pd.Series(5.0, index=pd.date_range("2026-01-01", periods=40, freq="h"))
    assert detect_continuous_flow(s) and not detect_continuous_flow(s.drop(s.index[20]))


def test_hourly_file_errors():
    good = pd.DataFrame({"timestamp": pd.date_range("2026-01-01", periods=96, freq="30min").astype(str), "litres": 1})
    assert parse_hourly(good).iloc[0] == 2
    for bad in (good.drop(columns="litres"), good.head(10), good.assign(litres=-1), pd.concat([good, good])):
        with pytest.raises(ValueError):
            parse_hourly(bad)

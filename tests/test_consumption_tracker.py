import datetime as dt

import pandas as pd
import pytest

from src.consumption_tracker import (
    RecordError, add_meter_period, add_record, daily_series, delete_records, merge_records, monthly_summary, overview,
    per_person, update_record, usage_from_meter, weekly_summary,
)
from src.data_validation import empty_records

D = dt.date


def test_add_edit_delete():
    r = add_record(empty_records(), D(2026, 1, 2), 300, 3)
    r = add_record(r, D(2026, 1, 1), 200, 2)
    assert r["date"].is_monotonic_increasing and len(r) == 2
    with pytest.raises(RecordError):
        add_record(r, D(2026, 1, 1), 999)
    assert add_record(r, D(2026, 1, 1), 999, replace=True)["litres"].tolist() == [999, 300]
    r = update_record(r, D(2026, 1, 1), D(2026, 1, 3), 250, occupants=4)
    assert r["litres"].tolist() == [300, 250]
    with pytest.raises(RecordError):
        update_record(r, D(2026, 1, 3), D(2026, 1, 2), 1)  # would collide with another day
    assert len(delete_records(r, [D(2026, 1, 3)])) == 1


@pytest.mark.parametrize("day, litres, people", [(D(2999, 1, 1), 1, 1), (D(2026, 1, 1), -1, 1), (D(2026, 1, 1), 1, 0),
                                                 (D(2026, 1, 1), float("nan"), 1)])
def test_bad_records_rejected(day, litres, people):
    with pytest.raises(RecordError):
        add_record(empty_records(), day, litres, people)


def test_meter_readings_spread_over_the_gap():
    r = add_record(empty_records(), D(2026, 1, 1), 400, meter_reading_kl=100.0)
    period = usage_from_meter(r, D(2026, 1, 5), 101.6)
    assert period.days == 4 and period.daily_litres == pytest.approx(400)
    r = add_meter_period(r, period, 101.6, 2, "House")
    assert len(r) == 5 and r["litres"].sum() == pytest.approx(2000)
    assert "average" in r["notes"].iloc[1] and r["meter_reading_kl"].iloc[-1] == 101.6
    with pytest.raises(RecordError):
        usage_from_meter(r, D(2026, 1, 6), 90)
    with pytest.raises(RecordError):
        usage_from_meter(empty_records(), D(2026, 1, 6), 90)


def test_summaries(make_records):
    r = make_records([100] * 31 + [120] * 28, "2026-01-01", occupants=2)
    months = monthly_summary(r)
    assert months["litres"].tolist() == [3100, 3360]
    assert months["change_pct"].iloc[1] == pytest.approx(20)
    assert months["per_person"].tolist() == [50, 60]
    assert weekly_summary(r)["litres"].sum() == 6460
    info = overview(r)
    assert info["avg_daily"] == pytest.approx(6460 / 59) and info["month_litres"] == 3360


def test_month_change_needs_the_previous_calendar_month(make_records):
    r = pd.concat([make_records([100] * 5, "2026-01-01"), make_records([200] * 5, "2026-03-01")], ignore_index=True)
    assert monthly_summary(r)["change_pct"].isna().all()


def test_gaps_stay_missing_not_zero(make_records):
    r = make_records([100, 200, 300]).drop(index=1)
    s = daily_series(r)
    assert len(s) == 3 and pd.isna(s.iloc[1])


def test_per_person_ignores_days_without_occupants(make_records):
    r = make_records([100, 900], occupants=[2, float("nan")])
    assert per_person(r) == 50
    assert per_person(make_records([100])) is None


def test_merge(make_records):
    old, new = make_records([1, 2, 3]), make_records([20, 30, 40], "2026-01-02")
    kept, clashes = merge_records(old, new, overwrite=False)
    assert clashes == 2 and kept["litres"].tolist() == [1, 2, 3, 40]
    assert merge_records(old, new, overwrite=True)[0]["litres"].tolist() == [1, 20, 30, 40]

import numpy as np
import pandas as pd
import pytest

from src.consumption_tracker import daily_series
from src.data_loader import load_sample
from src.forecasting import BASELINES, FEATURES, _clearly_better, build_rows, estimate_month, evaluate, forecast, metrics


def test_metrics():
    m = metrics([100, 200], [110, 180])
    assert m["MAE"] == 15 and m["RMSE"] == pytest.approx(np.sqrt(250)) and m["WAPE"] == 10 and m["MAPE"] == 10
    assert np.isnan(metrics([0, 200], [10, 180])["MAPE"])


def test_features_do_not_see_the_future():
    s = pd.Series(np.arange(60.0), index=pd.date_range("2026-01-01", periods=60))
    changed = s.copy()
    changed.iloc[40:] = 9999
    a, b = build_rows(s), build_rows(changed)
    past = a["origin"] < s.index[40]
    pd.testing.assert_frame_equal(a.loc[past, FEATURES], b.loc[past, FEATURES])


def test_split_is_chronological():
    ev = evaluate(daily_series(load_sample("synthetic")))
    assert ev.train_end < ev.validation_start < ev.test_start < ev.test_end
    assert ev.comparison["date"].min() >= ev.test_start
    assert (ev.comparison["origin"] < ev.comparison["date"]).all()
    assert ev.comparison["date"].is_unique
    assert ev.table["Chosen"].sum() == 1 and ev.trained_models_used


def test_amount_of_history_decides_the_method(make_records):
    rng = np.random.default_rng(0)
    assert forecast(make_records([1, 2, 3])) is None
    short = forecast(make_records(rng.normal(400, 20, 15)))
    assert short.evaluation is None and "average" in short.note
    middle = forecast(make_records(rng.normal(400, 20, 50)))
    assert not middle.evaluation.trained_models_used and len(middle.evaluation.table) == len(BASELINES)


def test_a_method_must_win_by_more_than_luck():
    dates = pd.date_range("2026-01-01", periods=70)
    rows = pd.DataFrame({"date": dates, "target": 400.0})
    simple = np.full(70, 440.0)
    lucky = np.where(np.arange(70) < 7, 400.0, 441.0)  # one very good week, slightly worse otherwise
    steady = np.full(70, 420.0)
    assert not _clearly_better(rows, lucky, simple)
    assert _clearly_better(rows, steady, simple)


def test_forecast_shape_and_level(make_records):
    result = forecast(make_records(np.random.default_rng(0).normal(400, 20, 120)))
    assert len(result.days) == 7 and result.days["date"].iloc[0] == pd.Timestamp("2026-05-01")
    assert result.days["litres"].between(370, 430).all()
    assert (result.days["low"] <= result.days["litres"]).all() and (result.days["low"] >= 0).all()


def test_weekly_pattern_is_learned(make_records):
    dates = pd.date_range("2026-01-01", periods=140)
    litres = np.where(dates.dayofweek >= 5, 700, 400) + np.random.default_rng(0).normal(0, 10, 140)
    days = forecast(make_records(litres)).days
    weekend = days["date"].dt.dayofweek >= 5
    assert days.loc[weekend, "litres"].min() > days.loc[~weekend, "litres"].max() + 200


def test_survives_gaps_and_zeros(make_records):
    r = make_records(np.r_[np.zeros(10), np.full(60, 300.0)]).drop(index=range(30, 45))
    assert forecast(r).days["litres"].notna().all()
    assert forecast(load_sample("naples")).days["litres"].notna().all()


def test_month_estimate_adds_up(make_records):
    r = make_records([100.0] * 20).drop(index=[5, 6]).reset_index(drop=True)
    month = estimate_month(r, forecast(r))
    assert (month["recorded_days"], month["missing_days"], month["remaining_days"]) == (18, 2, 11)
    assert month["total"] == pytest.approx(3100)


def test_month_estimate_moves_on_after_month_end(make_records):
    r = make_records([100.0] * 31)
    month = estimate_month(r, forecast(r))
    assert month["start"] == pd.Timestamp("2026-02-01") and month["total"] == pytest.approx(2800)

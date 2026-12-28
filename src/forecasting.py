"""Seven-day forecasts, chosen by chronological testing on the user's own history.

Every feature for a target day uses only records available on the day the forecast
is made (the "origin"), which is what keeps later data out of the training rows.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .consumption_tracker import daily_series

HORIZON = 7
MIN_FOR_BASELINE = 7
MIN_FOR_ML = 90
MIN_GAIN = 0.02  # another method must beat the default by at least 2%, and by more than luck

BASELINES = {
    "Historical average": "mean_all",
    "Moving average (7 days)": "mean_7",
    "Moving average (28 days)": "mean_28",
    "Same weekday average": "weekday_mean",
    "Combined average": "combined",
}
DEFAULT = "Combined average"  # the mean of the 28-day and same-weekday averages
BLEND = "Averages and models blended"
FEATURES = ["last", "mean_7", "mean_28", "std_28", "weekday_mean", "horizon", "dow_sin", "dow_cos", "weekend"]


def _models() -> dict:
    # Loaded on first use, so the site starts faster.
    from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
    from sklearn.linear_model import LinearRegression

    return {
        "Linear Regression": LinearRegression(),
        "Random Forest": RandomForestRegressor(n_estimators=150, min_samples_leaf=8, max_features=0.6,
                                               random_state=0, n_jobs=1),
        "Gradient Boosting": GradientBoostingRegressor(n_estimators=120, learning_rate=0.05, max_depth=2,
                                                       subsample=0.8, min_samples_leaf=10, random_state=0),
    }


def build_rows(series: pd.Series, horizon: int = HORIZON) -> pd.DataFrame:
    """One row per (origin, step ahead). `target` is missing for days not yet recorded."""
    s = series.astype(float)
    at_origin = pd.DataFrame({
        "mean_7": s.rolling(7, min_periods=3).mean(),
        "mean_28": s.rolling(28, min_periods=7).mean(),
        "std_28": s.rolling(28, min_periods=7).std(),
        "mean_all": s.expanding(min_periods=3).mean(),
        "last": s,
    })
    at_origin["mean_28"] = at_origin["mean_28"].fillna(at_origin["mean_all"])
    at_origin["mean_7"] = at_origin["mean_7"].fillna(at_origin["mean_28"])
    at_origin["std_28"] = at_origin["std_28"].fillna(0.0)
    at_origin["last"] = at_origin["last"].fillna(at_origin["mean_7"])

    longer = s.reindex(pd.date_range(s.index[0], s.index[-1] + pd.Timedelta(days=horizon), freq="D"))
    # For a target up to 7 days ahead, the same weekday 7+ days earlier is never after the origin.
    same_weekday = pd.concat([longer.shift(7 * k) for k in range(1, 5)], axis=1).mean(axis=1)

    blocks = []
    for step in range(1, horizon + 1):
        block = at_origin.copy()
        block["origin"], block["horizon"] = s.index, step
        block["date"] = s.index + pd.Timedelta(days=step)
        block["target"] = longer.reindex(block["date"]).to_numpy()
        block["weekday_mean"] = same_weekday.reindex(block["date"]).to_numpy()
        blocks.append(block)
    rows = pd.concat(blocks, ignore_index=True)
    rows["weekday_mean"] = rows["weekday_mean"].fillna(rows["mean_28"])
    rows["combined"] = (rows["mean_28"] + rows["weekday_mean"]) / 2
    day = rows["date"].dt.dayofweek
    rows["dow_sin"], rows["dow_cos"] = np.sin(2 * np.pi * day / 7), np.cos(2 * np.pi * day / 7)
    rows["weekend"] = (day >= 5).astype(float)
    return rows.dropna(subset=["mean_all"]).sort_values(["origin", "horizon"]).reset_index(drop=True)


def metrics(actual: np.ndarray, predicted: np.ndarray) -> dict:
    """MAE, RMSE and WAPE. MAPE is given only when no actual value is near zero."""
    actual, predicted = np.asarray(actual, float), np.asarray(predicted, float)
    err = np.abs(actual - predicted)
    out = {"MAE": err.mean(), "RMSE": float(np.sqrt((err ** 2).mean())),
           "WAPE": 100 * err.sum() / actual.sum() if actual.sum() > 0 else np.nan, "MAPE": np.nan}
    if len(actual) and actual.min() > 0.1 * actual.mean():
        out["MAPE"] = 100 * (err / actual).mean()
    return {k: float(v) for k, v in out.items()}


def _predict(name: str, model, rows: pd.DataFrame) -> np.ndarray:
    if name in BASELINES:
        values = rows[BASELINES[name]]
    elif name == BLEND:
        values = np.mean([rows["combined"], rows["combined"], *(m.predict(rows[FEATURES]) for m in model)], axis=0)
    else:
        values = model.predict(rows[FEATURES])
    return np.clip(np.asarray(values, float), 0, None)


def _fit(train: pd.DataFrame) -> dict:
    fitted: dict = dict.fromkeys(BASELINES)
    for name, model in _models().items():
        fitted[name] = model.fit(train[FEATURES], train["target"])
    fitted[BLEND] = [fitted["Linear Regression"], fitted["Gradient Boosting"]]
    return fitted


@dataclass
class Evaluation:
    table: pd.DataFrame        # one row per method, test-period scores
    best: str
    comparison: pd.DataFrame   # date, actual, predicted one to seven days ahead (test period)
    abs_errors: np.ndarray     # test errors of the chosen method
    train_end: pd.Timestamp
    validation_start: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    trained_models_used: bool


def _clearly_better(rows: pd.DataFrame, model: np.ndarray, simple: np.ndarray) -> bool:
    """True when the model's advantage is larger than week-to-week luck.

    Errors are averaged by target week, because forecasts for the same days are not
    independent, and the mean gain must exceed one standard error.
    """
    actual = rows["target"].to_numpy()
    gain = pd.Series(np.abs(actual - simple) - np.abs(actual - model))
    weekly = gain.groupby(((rows["date"] - rows["date"].min()).dt.days // 7).to_numpy()).mean()
    if len(weekly) < 3:
        return False
    enough = gain.mean() >= MIN_GAIN * np.abs(actual - simple).mean()
    return bool(enough and weekly.mean() > weekly.std(ddof=1) / np.sqrt(len(weekly)))


def evaluate(series: pd.Series) -> Evaluation | None:
    """Compare methods in time order: train, then validation (to choose), then test (to report).

    A training row is kept only if its target day falls before the period being scored.
    The choice is made on validation scores, so test scores are not biased by the choice.
    """
    observed = series.dropna()
    if len(observed) < 28:
        return None
    holdout = max(7, int(round(len(observed) * 0.2)))
    test_start = observed.index[-holdout]
    val_start = observed.index[-2 * holdout]
    rows = build_rows(series)
    known = rows.dropna(subset=["target"])
    val = known[(known["origin"] >= val_start - pd.Timedelta(days=1)) & (known["date"] < test_start)]
    test = known[known["origin"] >= test_start - pd.Timedelta(days=1)]
    use_ml = len(observed) >= MIN_FOR_ML

    def scored(cutoff: pd.Timestamp, part: pd.DataFrame) -> dict[str, np.ndarray]:
        fitted = _fit(known[known["date"] < cutoff]) if use_ml else dict.fromkeys(BASELINES)
        return {name: _predict(name, model, part) for name, model in fitted.items()}

    val_pred = scored(val_start, val)
    val_scores = {n: metrics(val["target"], p) for n, p in val_pred.items()}
    best = min(val_scores, key=lambda n: val_scores[n]["MAE"])
    if best != DEFAULT and not _clearly_better(val, val_pred[best], val_pred[DEFAULT]):
        best = DEFAULT

    test_pred = scored(test_start, test)
    table = pd.DataFrame([
        {"Method": n, "Validation MAE": val_scores[n]["MAE"], **metrics(test["target"], p), "Chosen": n == best}
        for n, p in test_pred.items()
    ])
    chosen = test.assign(predicted=test_pred[best])
    # One non-overlapping run of forecasts: made every seventh day, covering the next seven.
    age = (chosen["origin"] - (test_start - pd.Timedelta(days=1))).dt.days
    comparison = chosen[age % HORIZON == 0].sort_values("date")
    return Evaluation(
        table=table, best=best,
        comparison=comparison[["date", "origin", "target", "predicted"]]
        .rename(columns={"target": "actual"}).reset_index(drop=True),
        abs_errors=np.abs(chosen["target"] - chosen["predicted"]).to_numpy(),
        train_end=val_start - pd.Timedelta(days=1), validation_start=val_start,
        test_start=test_start, test_end=observed.index[-1], trained_models_used=use_ml,
    )


@dataclass
class Forecast:
    method: str
    days: pd.DataFrame          # date, litres, low, high
    note: str
    evaluation: Evaluation | None

    @property
    def total(self) -> float:
        return float(self.days["litres"].sum())


def forecast(records: pd.DataFrame) -> Forecast | None:
    """Forecast the seven days after the last record. None when fewer than 7 days exist."""
    series = daily_series(records)
    count = int(series.notna().sum())
    if count < MIN_FOR_BASELINE:
        return None
    result = evaluate(series)
    rows = build_rows(series)
    future = rows[rows["origin"] == series.index[-1]]

    if result is None:
        method = "Historical average"
        note = (f"You have {count} days of records. With fewer than 28, methods cannot be tested fairly, so this is "
                "simply the average of your recorded days, and no accuracy figure is available.")
        values = _predict(method, None, future)
        spread = float(series.std())
    else:
        method = result.best
        known = rows.dropna(subset=["target"])
        model = None if method in BASELINES else _fit(known)[method]
        values = _predict(method, model, future)
        spread = float(np.quantile(result.abs_errors, 0.8))
        if result.trained_models_used:
            why = ("no other method was clearly better on an earlier part of your history" if method == DEFAULT
                   else "it was clearly better on an earlier part of your history")
            note = f"{method} is used because {why}. Its accuracy below comes from later days it had not seen."
        else:
            note = (f"You have {count} days of records. Trained models need {MIN_FOR_ML}, so only simple averages were "
                    f"compared. The one used here is the {method[0].lower() + method[1:]}.")
    days = pd.DataFrame({"date": future["date"].to_numpy(), "litres": values})
    days["low"], days["high"] = np.clip(values - spread, 0, None), values + spread
    return Forecast(method, days, note, result)


def estimate_month(records: pd.DataFrame, result: Forecast) -> dict:
    """Total for the month being recorded: known days plus estimates for the rest.

    Days beyond the seven-day forecast use its daily average. Days already past but
    not recorded use the average of the recorded days in that month.
    """
    last = records["date"].max()
    if last.is_month_end:  # month finished: estimate the next one
        start = last + pd.Timedelta(days=1)
    else:
        start = last.replace(day=1)
    end = start + pd.offsets.MonthEnd(0)
    month = records[(records["date"] >= start) & (records["date"] <= end)]
    recorded = float(month["litres"].sum())
    past_days = max(0, (last - start).days + 1)
    missing = past_days - len(month)
    filled = missing * float(month["litres"].mean()) if missing and len(month) else 0.0
    ahead = result.days[result.days["date"] <= end]
    remaining = (end - last).days if last >= start else (end - start).days + 1
    beyond = max(0, remaining - len(ahead))
    future = float(ahead["litres"].sum()) + beyond * float(result.days["litres"].mean())
    return {"start": start, "end": end, "recorded": recorded, "recorded_days": len(month),
            "missing_days": missing, "filled": filled, "remaining_days": remaining, "future": future,
            "total": recorded + filled + future}

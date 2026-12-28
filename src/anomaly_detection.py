"""Find unusually high water use and explain it.

A warning means "this day is much higher than your own recent pattern". It can point
to a leak, but guests, cleaning or gardening look the same in a daily total, so the
module never states that a leak exists.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from .utils import fmt_litres

MIN_HISTORY = 14           # days needed before any day is judged
MIN_ISOLATION_FOREST = 60  # days needed before the model joins the vote
RISK_LEVELS = ("Watch", "Elevated", "High")


@dataclass(frozen=True)
class DetectorSettings:
    window: int = 28            # recent normal days that form the baseline
    max_age_days: int = 90      # older days are ignored, e.g. after a long gap
    z_limit: float = 2.5        # rolling standard deviations above the mean
    iqr_factor: float = 1.5     # Tukey fence above the third quartile
    min_increase: float = 0.20  # smaller rises are not worth a warning
    min_extra_litres: float = 20.0
    sustained_increase: float = 0.18  # 7-day average against the earlier baseline
    votes_needed: int = 2
    rebaseline_after: int = 21  # consecutive flags after which the level is the new normal


ALERT_COLUMNS = ["date", "actual", "expected", "difference_pct", "extra_litres", "risk", "pattern",
                 "methods", "reason", "action"]


def _isolation_votes(litres: np.ndarray) -> np.ndarray:
    """Mark days the Isolation Forest scores as outliers on the high side.

    It sees the whole history at once, so it is a look-back check and is only ever
    one vote alongside the rolling methods.
    """
    s = pd.Series(litres)
    median = s.rolling(28, min_periods=7, center=True).median().fillna(s.median())
    features = pd.DataFrame({
        "ratio": s / median.replace(0, np.nan).fillna(1.0),
        "change": (s - s.shift()).fillna(0.0) / max(s.median(), 1.0),
        "week_ratio": s.rolling(3, min_periods=1).mean() / median.replace(0, np.nan).fillna(1.0),
    })
    model = IsolationForest(n_estimators=150, contamination="auto", random_state=0)
    model.fit(features)
    return (model.score_samples(features) < -0.60) & (features["ratio"].to_numpy() > 1)


def analyse(records: pd.DataFrame, settings: DetectorSettings = DetectorSettings()) -> pd.DataFrame:
    """Judge every day against the days before it.

    Returns one row per record with the expected use, the upper limit and the methods
    that flagged it. Expected use never includes the day itself or later days, and
    flagged days are kept out of the baseline so a leak cannot hide itself.
    """
    data = records.sort_values("date").reset_index(drop=True)
    n = len(data)
    litres = data["litres"].to_numpy(dtype=float)
    dates = data["date"].to_numpy()
    # With occupants known for every day, compare use per person so guests are not leaks.
    by_person = n > 0 and data["occupants"].notna().all()
    people = data["occupants"].to_numpy(dtype=float) if by_person else np.ones(n)
    rate = litres / people

    forest = _isolation_votes(rate) if n >= MIN_ISOLATION_FOREST else np.zeros(n, dtype=bool)
    expected, upper = np.full(n, np.nan), np.full(n, np.nan)
    methods: list[list[str]] = [[] for _ in range(n)]
    flagged = np.zeros(n, dtype=bool)
    normal: list[int] = []
    streak: list[int] = []

    for i in range(n):
        recent = [j for j in normal if (dates[i] - dates[j]) <= np.timedelta64(settings.max_age_days, "D")]
        base = rate[recent[-settings.window:]]
        if len(base) >= MIN_HISTORY:
            mean, std = base.mean(), base.std(ddof=1)
            q1, q3 = np.percentile(base, [25, 75])
            z_line = mean + settings.z_limit * std
            iqr_line = q3 + settings.iqr_factor * (q3 - q1)
            expected[i], upper[i] = mean * people[i], z_line * people[i]
            big_enough = (rate[i] >= mean * (1 + settings.min_increase)
                          and litres[i] - expected[i] >= settings.min_extra_litres)
            votes = []
            if rate[i] > z_line:
                votes.append("Rolling average and deviation")
            if rate[i] > iqr_line:
                votes.append("Interquartile range")
            if forest[i]:
                votes.append("Isolation Forest")
            if big_enough and len(votes) >= settings.votes_needed:
                methods[i] = votes

            week = [j for j in range(max(0, i - 6), i + 1) if dates[i] - dates[j] <= np.timedelta64(6, "D")]
            before = rate[[j for j in recent if j < week[0]][-settings.window:]]
            if len(week) == 7 and len(before) >= MIN_HISTORY:
                rise = rate[week].mean() - before.mean()
                margin = 3 * before.std(ddof=1) / np.sqrt(7)
                most_days_high = (rate[week] > np.percentile(before, 75)).sum() >= 6
                if (rise >= settings.sustained_increase * before.mean() and rise > margin and most_days_high
                        and rise * people[i] >= settings.min_extra_litres and rate[i] > before.mean()):
                    methods[i] = methods[i] + ["Seven-day average"]
                    expected[i] = before.mean() * people[i]

        flagged[i] = bool(methods[i])
        if flagged[i]:
            streak.append(i)
            if len(streak) >= settings.rebaseline_after:
                normal, streak = streak[-settings.window:], []
        else:
            normal.append(i)
            streak = []

    out = data[["date", "litres", "occupants"]].copy()
    out["expected"], out["upper"], out["flagged"], out["methods"] = expected, upper, flagged, methods
    return out


def _risk(actual: float, expected: float, methods: list[str], run: int) -> str:
    ratio = actual / expected if expected > 0 else np.inf
    if ratio >= 1.8 or (ratio >= 1.4 and run >= 3) or run >= 7:
        return "High"
    if ratio >= 1.4 or run >= 3 or len(methods) >= 3:
        return "Elevated"
    return "Watch"


def _explain(row: pd.Series, run: int) -> tuple[str, str, str]:
    pct = (row["litres"] / row["expected"] - 1) * 100 if row["expected"] > 0 else np.inf
    size = f"{pct:.0f}% above" if np.isfinite(pct) else "well above"
    lead = f"You used {fmt_litres(row['litres'])}, {size} the {fmt_litres(row['expected'])} expected from your recent days."
    if run >= 3 or "Seven-day average" in row["methods"]:
        days = f" for {run} days in a row" if run > 1 else " over the past week"
        return ("Continued high use",
                f"{lead} Use has stayed high{days}. A lasting rise can come from a toilet that keeps running, "
                "a dripping tap or a buried pipe, or from a change in routine.",
                "Close every tap and note the meter. Wait 30 minutes without using water. If the meter "
                "has moved, water is escaping somewhere: check the toilets first, then call a plumber.")
    if np.isfinite(pct) and pct < 80:
        return ("High day",
                f"{lead} This may be extra use, such as guests, cleaning or gardening, or possible leakage.",
                "Think back to what happened that day. If nothing explains it, check taps, toilet "
                "connections and the storage tank, and watch the next few days.")
    return ("Sudden increase",
            f"{lead} A jump this large may be a tank overflow, a tap left open, a burst fitting, or one-off heavy use.",
            "Check the storage tank float valve, outdoor taps and visible pipes today. "
            "If the next reading is also high, do the 30-minute meter test.")


def detect_anomalies(records: pd.DataFrame, settings: DetectorSettings = DetectorSettings()) -> pd.DataFrame:
    """Warnings, newest first. Empty when nothing is unusual or history is too short."""
    result = analyse(records, settings)
    rows, run, last = [], 0, None
    for _, row in result.iterrows():
        if not row["flagged"]:
            run, last = 0, None
            continue
        run = run + 1 if last is not None and (row["date"] - last).days == 1 else 1
        last = row["date"]
        pattern, reason, action = _explain(row, run)
        pct = (row["litres"] / row["expected"] - 1) * 100 if row["expected"] > 0 else np.nan
        rows.append({
            "date": row["date"], "actual": row["litres"], "expected": row["expected"], "difference_pct": pct,
            "extra_litres": row["litres"] - row["expected"],
            "risk": _risk(row["litres"], row["expected"], row["methods"], run),
            "pattern": pattern, "methods": ", ".join(row["methods"]), "reason": reason, "action": action,
        })
    return pd.DataFrame(rows, columns=ALERT_COLUMNS).iloc[::-1].reset_index(drop=True)


# --- hourly data -----------------------------------------------------------

@dataclass
class ContinuousFlow:
    start: pd.Timestamp
    end: pd.Timestamp
    hours: int
    min_litres_per_hour: float

    @property
    def litres_per_day(self) -> float:
        return self.min_litres_per_hour * 24


def detect_continuous_flow(hourly: pd.Series, min_hours: int = 24, threshold: float = 0.5) -> list[ContinuousFlow]:
    """Periods in which water never stopped flowing for at least `min_hours`.

    Homes normally have hours with no use at all, especially at night. Flow in every
    hour of a full day is a stronger leak indicator than a high daily total.
    """
    s = hourly.sort_index()
    s = s.reindex(pd.date_range(s.index[0], s.index[-1], freq="h"))  # a missing hour ends a run
    flowing = s > threshold
    runs = (flowing != flowing.shift()).cumsum()
    return [
        ContinuousFlow(part.index[0], part.index[-1], len(part), float(part.quantile(0.05)))
        for key, part in s.groupby(runs)
        if flowing[part.index[0]] and len(part) >= min_hours
    ]


def parse_hourly(frame: pd.DataFrame) -> pd.Series:
    """Read `timestamp` and `litres` columns; raises ValueError with a readable message."""
    table = frame.rename(columns=lambda c: str(c).strip().lower())
    if not {"timestamp", "litres"} <= set(table.columns):
        raise ValueError("The file needs two columns named timestamp and litres.")
    when = pd.to_datetime(table["timestamp"], errors="coerce", format="ISO8601")
    value = pd.to_numeric(table["litres"], errors="coerce")
    bad = when.isna() | value.isna() | (value < 0)
    if bad.any():
        rows = ", ".join(str(i + 2) for i in np.flatnonzero(bad)[:5])
        raise ValueError(f"{int(bad.sum())} rows have a bad timestamp or value (rows {rows}). "
                         "Use times like 2026-03-01 14:00 and litres of 0 or more.")
    if when.duplicated().any():
        raise ValueError("Some timestamps are repeated. Each time should appear once.")
    s = pd.Series(value.to_numpy(dtype=float), index=pd.DatetimeIndex(when)).sort_index()
    if len(s) < 48 or s.index.to_series().diff().median() > pd.Timedelta(hours=1):
        raise ValueError("At least 48 readings taken hourly or more often are needed.")
    return s.resample("h").sum(min_count=1)

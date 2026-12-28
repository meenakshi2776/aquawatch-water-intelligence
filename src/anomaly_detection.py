"""Find unusually high water use and explain it.

A warning means "this day is much higher than your own recent pattern". It can point
to a leak, but guests, cleaning or gardening look the same in a daily total, so the
module never states that a leak exists.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .utils import LEAK, NOT_A_LEAK, fmt_litres

MIN_HISTORY = 14           # days needed before any day is judged
MIN_ISOLATION_FOREST = 60  # days needed before the model joins the vote
RISK_LEVELS = ("Watch", "Elevated", "High")


@dataclass(frozen=True)
class DetectorSettings:
    window: int = 28            # recent normal days that form the baseline
    max_age_days: int = 90      # older days are ignored, e.g. after a long gap
    z_limit: float = 3.5        # rolling standard deviations above the mean
    iqr_factor: float = 2.5     # fence above the third quartile
    min_increase: float = 0.20  # smaller rises are not worth a warning
    min_extra_litres: float = 20.0
    sustained_increase: float = 0.18  # 7-day average against the earlier baseline
    votes_needed: int = 2
    weekday_days: int = 56      # normal days used to learn the weekly routine
    slow_leak_score: float = 4.0  # standard errors above the earlier level
    slow_leak_increase: float = 0.08
    rebaseline_after: int = 21  # consecutive flags after which the level is the new normal


SENSITIVITY = {
    "Fewer warnings": DetectorSettings(z_limit=4.5, iqr_factor=3.5, sustained_increase=0.35, slow_leak_score=5.0),
    "Balanced": DetectorSettings(),
    "More warnings": DetectorSettings(z_limit=2.5, iqr_factor=1.5, slow_leak_score=3.0),
}
ALERT_COLUMNS = ["date", "actual", "expected", "difference_pct", "extra_litres", "risk", "pattern",
                 "methods", "reason", "action", "check", "run_start"]


def _isolation_votes(litres: np.ndarray) -> np.ndarray:
    """Mark days the Isolation Forest scores as outliers on the high side.

    It sees the whole history at once, so it is a look-back check and is only ever
    one vote alongside the rolling methods.
    """
    from sklearn.ensemble import IsolationForest  # loaded on first use, so the site starts faster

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


def _weekday_effect(rate: np.ndarray, weekday: np.ndarray, days: list[int]) -> np.ndarray:
    """How much each weekday differs from the average, shrunk towards zero when few weeks are known."""
    effect = np.zeros(7)
    if len(days) >= 28:
        mean = rate[days].mean()
        for d in range(7):
            same = rate[[j for j in days if weekday[j] == d]]
            if len(same) >= 3:
                effect[d] = (np.median(same) - mean) * len(same) / (len(same) + 2)
        effect -= effect.mean()
    return effect


def _slow_rise(level: np.ndarray, week: list[int], earlier: list[int], people: float,
               settings: DetectorSettings) -> bool:
    """A small rise that is steady: too low for the other checks on any one day, but present all week.

    The standard error allows for the fact that one day's use resembles the next.
    """
    if len(earlier) < 35:
        return False
    before = level[earlier]
    spread = before.std(ddof=7)
    if spread == 0:
        return False
    link = np.clip(np.corrcoef(before[:-1], before[1:])[0, 1], 0, 0.9)
    error = spread * np.sqrt((1 + link) / (1 - link) * (1 / len(week) + 1 / len(before)))
    rise = level[week].mean() - before.mean()
    return bool(rise > settings.slow_leak_score * error and rise >= settings.slow_leak_increase * before.mean()
                and rise * people >= settings.min_extra_litres and (level[week] > before.mean()).sum() >= 6
                and level[week[-1]] > before.mean())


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
    weekday = data["date"].dt.dayofweek.to_numpy()
    checked = data["leak_check"].to_numpy() if "leak_check" in data else np.full(n, None)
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
        # Remove the weekly routine first, so laundry day is not mistaken for a leak.
        effect = _weekday_effect(rate, weekday, recent[-settings.weekday_days:])
        level = rate - effect[weekday]
        base = level[recent[-settings.window:]]
        if len(base) >= MIN_HISTORY:
            mean, std = base.mean(), base.std(ddof=1)
            q1, q3 = np.percentile(base, [25, 75])
            z_line = mean + settings.z_limit * std
            iqr_line = q3 + settings.iqr_factor * (q3 - q1)
            usual = max(mean + effect[weekday[i]], 0.0)
            expected[i], upper[i] = usual * people[i], max(z_line + effect[weekday[i]], 0.0) * people[i]
            big_enough = (rate[i] >= usual * (1 + settings.min_increase)
                          and litres[i] - expected[i] >= settings.min_extra_litres)
            votes = []
            if level[i] > z_line:
                votes.append("Rolling average and deviation")
            if level[i] > iqr_line:
                votes.append("Interquartile range")
            if forest[i]:
                votes.append("Isolation Forest")
            if big_enough and len(votes) >= settings.votes_needed:
                methods[i] = votes

            week = [j for j in range(max(0, i - 6), i + 1) if dates[i] - dates[j] <= np.timedelta64(6, "D")]
            earlier = [j for j in recent if j < week[0]]
            before = level[earlier[-settings.window:]]
            if len(week) == 7 and len(before) >= MIN_HISTORY:
                rise = level[week].mean() - before.mean()
                margin = 3 * before.std(ddof=1) / np.sqrt(7)
                most_days_high = (level[week] > np.percentile(before, 75)).sum() >= 6
                if (rise >= settings.sustained_increase * before.mean() and rise > margin and most_days_high
                        and rise * people[i] >= settings.min_extra_litres and level[i] > before.mean()):
                    methods[i] = methods[i] + ["Seven-day average"]
                    expected[i] = max(before.mean() + effect[weekday[i]], 0.0) * people[i]
                elif not methods[i] and _slow_rise(level, week, earlier[-settings.weekday_days:], people[i], settings):
                    methods[i] = ["Slow rise"]
                    expected[i] = max(level[earlier[-settings.weekday_days:]].mean() + effect[weekday[i]], 0.0) * people[i]

        if checked[i] == NOT_A_LEAK:  # the user knows the cause, so learn from it
            methods[i] = []
        elif checked[i] == LEAK and not methods[i] and not np.isnan(expected[i]):
            methods[i] = ["Confirmed by you"]
        flagged[i] = bool(methods[i])
        if flagged[i]:
            streak.append(i)
            if len(streak) >= settings.rebaseline_after:
                normal, streak = streak[-settings.window:], []
        else:
            normal.append(i)
            streak = []

    out = data[["date", "litres", "occupants"]].copy()
    out["leak_check"] = checked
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
    if row["methods"] == ["Slow rise"]:
        return ("Slow rise",
                f"{lead} No single day stands out, but the past week has been steadily above your usual level. "
                "This can be a small constant leak, such as a dripping tap or a toilet valve that does not seal, "
                "or a change in routine.",
                "Do the overnight meter test on this page. It finds leaks too small to see in daily totals.")
    if run >= 3 or "Seven-day average" in row["methods"]:
        days = f" for {run} days in a row" if run > 1 else " over the past week"
        return ("Continued high use",
                f"{lead} Use has stayed high{days}. A lasting rise can come from a toilet that keeps running, "
                "a dripping tap or a buried pipe, or from a change in routine.",
                "Note the meter at bedtime, use no water overnight, and read it again in the morning. If it "
                "moved, water is escaping somewhere: check the toilets first, then call a plumber.")
    if np.isfinite(pct) and pct < 80:
        return ("High day",
                f"{lead} This may be extra use, such as guests, cleaning or gardening, or possible leakage.",
                "Think back to what happened that day. If nothing explains it, check taps, toilet "
                "connections and the storage tank, and watch the next few days.")
    return ("Sudden increase",
            f"{lead} A jump this large may be a tank overflow, a tap left open, a burst fitting, or one-off heavy use.",
            "Check the storage tank float valve, outdoor taps and visible pipes today. "
            "If the next reading is also high, do the overnight meter test on this page.")


def detect_anomalies(records: pd.DataFrame, settings: DetectorSettings = DetectorSettings()) -> pd.DataFrame:
    """Warnings, newest first. Empty when nothing is unusual or history is too short."""
    result = analyse(records, settings)
    rows, run, last, run_start = [], 0, None, None
    for _, row in result.iterrows():
        if not row["flagged"]:
            run, last = 0, None
            continue
        run = run + 1 if last is not None and (row["date"] - last).days == 1 else 1
        last = row["date"]
        run_start = row["date"] if run == 1 else run_start
        pattern, reason, action = _explain(row, run)
        pct = (row["litres"] / row["expected"] - 1) * 100 if row["expected"] > 0 else np.nan
        rows.append({
            "date": row["date"], "actual": row["litres"], "expected": row["expected"], "difference_pct": pct,
            "extra_litres": row["litres"] - row["expected"],
            "risk": _risk(row["litres"], row["expected"], row["methods"], run),
            "pattern": pattern, "methods": ", ".join(row["methods"]), "reason": reason, "action": action,
            "check": row["leak_check"], "run_start": run_start,
        })
    return pd.DataFrame(rows, columns=ALERT_COLUMNS).iloc[::-1].reset_index(drop=True)


def mark_run(records: pd.DataFrame, alerts: pd.DataFrame, run_start: pd.Timestamp, found: str | None) -> pd.DataFrame:
    """Store what the user found for every day of one run of warnings."""
    days = alerts.loc[alerts["run_start"] == run_start, "date"]
    out = records.copy()
    out.loc[out["date"].isin(days), "leak_check"] = found
    return out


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


def drip_days(hourly: pd.Series, threshold: float = 0.5) -> list[pd.Timestamp]:
    """Full days on which water stopped for only one hour. This can be a slow drip.

    A drip under 1 litre an hour does not move a 1-litre meter every hour, so the strict
    check above misses it.
    """
    complete = hourly.groupby(hourly.index.normalize())
    return [day for day, part in complete if part.notna().sum() == 24 and (part <= threshold).sum() == 1]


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

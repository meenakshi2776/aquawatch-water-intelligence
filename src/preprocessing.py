"""Prepare source data: aggregate raw sensor events and build the synthetic household."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

# Fixtures in WEUSEDTO that were monitored during both campaigns. The washing
# machine was only connected from September 2019 and the dishwasher log holds one
# of two programmes, so including them would create steps that are not real changes.
CORE_FIXTURES = {
    "feed_Kitchenfaucet.MYD.csv": ("kitchen_tap", 0.001),
    "feed_Washbasin.MYD.csv": ("washbasin", 0.001),
    "feed_Shower.MYD.csv": ("shower", 0.001),
    "feed_Bidet.MYD.csv": ("bidet", 0.001),
    "feed.Toilet.csv": ("toilet", 1.0),
}
EXTRA_FIXTURES = {
    "feed_Washingmachine.MYD.csv": ("washing_machine", 0.001),
    "feed_Dishwasher30.MYD.csv": ("dishwasher_30min", 1.0),
}
_CAMPAIGN_START = 1.5e9  # rejects the single 1970 timestamp in the washbasin feed


def read_weusedto_feed(path: Path, to_litres: float) -> pd.Series:
    """One event file as litres indexed by local time. Files differ in header and separator."""
    times, values = [], []
    for line in path.read_text().splitlines():
        parts = line.replace(",", " ").split()
        if len(parts) >= 2 and parts[0].isdigit() and float(parts[0]) > _CAMPAIGN_START:
            times.append(int(parts[0]))
            values.append(float(parts[1]) * to_litres)
    index = pd.to_datetime(times, unit="s", utc=True).tz_convert("Europe/Rome").tz_localize(None)
    return pd.Series(values, index=index, dtype="float64").sort_index()


def build_weusedto(raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (daily litres by fixture, hourly litres for the core fixtures)."""
    feeds = {name: read_weusedto_feed(raw_dir / file, k)
             for file, (name, k) in {**CORE_FIXTURES, **EXTRA_FIXTURES}.items()}
    daily = pd.DataFrame({name: s.groupby(s.index.normalize()).sum() for name, s in feeds.items()})
    # A day counts only if all three main sensors reported; otherwise the total would be too low.
    complete = daily[["kitchen_tap", "washbasin", "shower"]].notna().all(axis=1)
    daily = daily[complete & (daily.index >= "2019-03-01") & (daily.index <= "2020-11-02")]
    core = [name for name, _ in CORE_FIXTURES.values()]
    daily = daily.fillna(0.0)
    daily.insert(0, "total_core", daily[core].sum(axis=1))
    daily.index.name = "date"

    events = pd.concat([feeds[name] for name in core]).sort_index()
    hourly = events.resample("h").sum()
    hourly = hourly[hourly.index.normalize().isin(daily.index)]
    hourly.index.name = "timestamp"
    return daily.round(3), hourly.round(3).to_frame("litres")


def read_daiad(path: Path) -> dict[str, pd.Series]:
    """DAIAD trial A: daily litres for each home, from hourly meter readings.

    A day is kept only when at least 20 readings arrived, so its total is complete.
    """
    raw = pd.read_csv(path, sep=";")
    raw["when"] = pd.to_datetime(raw["datetime"], format="%d/%m/%Y %H:%M:%S")
    homes = {}
    for key, home in raw.groupby("user.key"):
        home = home.sort_values("when")
        day = home["when"].dt.normalize()
        used = home["meter.reading"].diff().where(home["when"].diff() <= pd.Timedelta(hours=6))
        total = used.groupby(day).sum(min_count=20)
        total[used.groupby(day).min() < 0] = np.nan  # the meter was reset or replaced
        homes[key] = total.asfreq("D").rename("litres")
    return homes


# --- synthetic household ---------------------------------------------------

LEAK_EVENTS = (
    # kind, start as a share of the series, length in days, extra litres per day
    ("Running toilet", 0.42, 9, 190),
    ("Tank overflow", 0.62, 1, 900),
    ("Burst fitting", 0.80, 2, 650),
)


def synthetic_household(start: str = "2026-01-01", days: int = 330, occupants: int = 4,
                        seed: int = 7, events: tuple = LEAK_EVENTS) -> pd.DataFrame:
    """Simulate daily use for a made-up household, with known leaks for testing.

    `event` names the injected leak on each day ('' when none) and is the ground truth.
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=days, freq="D")
    doy = dates.dayofyear.to_numpy()
    people = np.full(days, occupants)
    for visit in rng.choice(np.arange(20, days - 5), size=max(1, days // 90), replace=False):
        people[visit:visit + rng.integers(2, 5)] += rng.integers(1, 3)
    summer = 1 + 0.12 * np.cos(2 * np.pi * (doy - 130) / 365)  # peaks around 10 May
    noise = np.zeros(days)
    for i in range(1, days):
        noise[i] = 0.35 * noise[i - 1] + rng.normal(0, 0.055)
    litres = 98 * people * summer * (1 + noise)
    weekend = dates.dayofweek.to_numpy() >= 5
    litres += np.where(weekend, 38, 0) + np.where(np.isin(dates.dayofweek, [2, 6]), 70, 0)  # cleaning, laundry
    label = np.full(days, "", dtype=object)
    for kind, share, length, extra in events:
        i = int(share * days)
        litres[i:i + length] += extra * rng.uniform(0.85, 1.15, size=len(litres[i:i + length]))
        label[i:i + length] = kind
    return pd.DataFrame({"date": dates, "litres": litres.round(0), "occupants": people, "event": label})


def synthetic_hourly(start: str = "2026-03-02", days: int = 21, leak_day: int | None = 14,
                     leak_lph: float = 9.0, seed: int = 11) -> pd.DataFrame:
    """Hourly use for the same made-up family; a constant small flow starts on `leak_day`."""
    rng = np.random.default_rng(seed)
    shape = np.array([0, 0, 0, 0, 0, 1, 5, 9, 8, 5, 3, 2, 3, 3, 2, 2, 3, 4, 6, 7, 6, 4, 2, 0.3])
    index = pd.date_range(start, periods=24 * days, freq="h", name="timestamp")
    weight = shape[index.hour]
    litres = rng.gamma(2.0, weight * 430 / shape.sum() / 2.0 + 1e-9)
    litres[rng.random(len(litres)) < 0.12] = 0
    if leak_day is not None:
        litres[24 * leak_day + 3:] += leak_lph
    return pd.DataFrame({"litres": litres.round(1)}, index=index)

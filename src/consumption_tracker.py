"""Add, edit and delete daily records, and summarise them by day, week and month."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data_validation import _as_records
from .utils import LITRES_PER_KL


class RecordError(ValueError):
    """A record was rejected; the message is safe to show to the user."""


def _check(day: dt.date, litres: float, occupants: int | None, meter: float | None) -> None:
    if day > dt.date.today() + dt.timedelta(days=1):  # one day of slack for time zones
        raise RecordError("The date is in the future.")
    if litres is None or not np.isfinite(litres) or litres < 0:
        raise RecordError("Water used must be 0 or more.")
    if occupants is not None and occupants < 1:
        raise RecordError("Occupants must be 1 or more.")
    if meter is not None and meter < 0:
        raise RecordError("The meter reading must be 0 or more.")


def add_record(records: pd.DataFrame, day: dt.date, litres: float, occupants: int | None = None,
               property_type: str | None = None, meter_reading_kl: float | None = None,
               notes: str = "", replace: bool = False) -> pd.DataFrame:
    _check(day, litres, occupants, meter_reading_kl)
    stamp = pd.Timestamp(day)
    exists = records["date"].eq(stamp)
    if exists.any():
        if not replace:
            raise RecordError(f"There is already a record for {day:%d %b %Y}. Tick 'Replace' to overwrite it.")
        records = records[~exists]
    row = pd.DataFrame([{
        "date": stamp, "litres": float(litres),
        "meter_reading_kl": np.nan if meter_reading_kl is None else meter_reading_kl,
        "occupants": np.nan if occupants is None else occupants,
        "property_type": property_type, "notes": (notes or "").strip(),
    }])
    return _as_records(pd.concat([records, row], ignore_index=True) if len(records) else row)


def update_record(records: pd.DataFrame, original: dt.date, day: dt.date, litres: float, **details) -> pd.DataFrame:
    stamp = pd.Timestamp(original)
    if not records["date"].eq(stamp).any():
        raise RecordError("That record no longer exists.")
    found = records.loc[records["date"].eq(stamp), "leak_check"].iloc[0]
    out = add_record(records[records["date"] != stamp], day, litres, **details)
    out.loc[out["date"].eq(pd.Timestamp(day)), "leak_check"] = found
    return out


def delete_records(records: pd.DataFrame, days: list[dt.date]) -> pd.DataFrame:
    stamps = [pd.Timestamp(d) for d in days]
    return records[~records["date"].isin(stamps)].reset_index(drop=True)


def merge_records(existing: pd.DataFrame, incoming: pd.DataFrame, overwrite: bool) -> tuple[pd.DataFrame, int]:
    """Combine an import with existing records. Returns the result and the number of clashing dates."""
    if existing.empty:
        return incoming.reset_index(drop=True), 0
    clash = incoming["date"].isin(existing["date"])
    if overwrite:
        base, new = existing[~existing["date"].isin(incoming["date"])], incoming
    else:
        base, new = existing, incoming[~clash]
    parts = [p for p in (base, new) if len(p)]
    return _as_records(pd.concat(parts, ignore_index=True)), int(clash.sum())


@dataclass
class MeterPeriod:
    start: dt.date          # first day covered
    end: dt.date            # last day covered
    total_litres: float

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def daily_litres(self) -> float:
        return self.total_litres / self.days


def usage_from_meter(records: pd.DataFrame, day: dt.date, reading_kl: float) -> MeterPeriod:
    """Water used since the last meter reading, for people who read the meter now and then."""
    earlier = records[(records["date"] < pd.Timestamp(day)) & records["meter_reading_kl"].notna()]
    if earlier.empty:
        raise RecordError("There is no earlier meter reading to compare with. Enter a previous reading as well.")
    last = earlier.sort_values("date").iloc[-1]
    return meter_period(last["date"].date(), last["meter_reading_kl"], day, reading_kl)


def meter_period(previous_day: dt.date, previous_kl: float, day: dt.date, reading_kl: float) -> MeterPeriod:
    if day <= previous_day:
        raise RecordError("The new reading must be on a later date than the previous one.")
    if reading_kl < previous_kl:
        raise RecordError(f"This reading ({reading_kl:g} kL) is lower than the previous one ({previous_kl:g} kL). "
                          "Check the number, or enter the amount used if the meter was replaced.")
    return MeterPeriod(previous_day + dt.timedelta(days=1), day, (reading_kl - previous_kl) * LITRES_PER_KL)


def add_meter_period(records: pd.DataFrame, period: MeterPeriod, reading_kl: float, occupants: int | None,
                     property_type: str | None, notes: str = "", replace: bool = False) -> pd.DataFrame:
    """Store a meter period as equal daily averages, each labelled as an average."""
    out = records
    for offset in range(period.days):
        day = period.start + dt.timedelta(days=offset)
        note = notes
        if period.days > 1:
            note = f"{notes} [Daily average from meter, {period.start:%d %b} to {period.end:%d %b}]".strip()
        out = add_record(out, day, period.daily_litres, occupants, property_type,
                         reading_kl if day == period.end else None, note, replace)
    return out


# --- summaries -------------------------------------------------------------

def daily_series(records: pd.DataFrame) -> pd.Series:
    """Litres on an unbroken calendar. Days with no record stay missing, never zero."""
    if records.empty:
        return pd.Series(dtype="float64", index=pd.DatetimeIndex([]))
    s = records.set_index("date")["litres"].sort_index()
    return s.reindex(pd.date_range(s.index[0], s.index[-1], freq="D", name="date"))


def per_person(records: pd.DataFrame) -> float | None:
    """Litres per person per day, using only the days with a known number of occupants."""
    known = records.dropna(subset=["occupants"])
    return None if known.empty else float(known["litres"].sum() / known["occupants"].sum())


def _period_table(records: pd.DataFrame, freq: str) -> pd.DataFrame:
    if records.empty:
        return pd.DataFrame(columns=["start", "litres", "days_recorded", "days_in_period", "avg_daily", "per_person"])
    keyed = records.assign(period=records["date"].dt.to_period(freq))
    keyed["known_litres"] = keyed["litres"].where(keyed["occupants"].notna())
    g = keyed.groupby("period")
    out = pd.DataFrame({
        "litres": g["litres"].sum(), "days_recorded": g.size(),
        "known": g["known_litres"].sum(min_count=1), "person_days": g["occupants"].sum(min_count=1),
    })
    out["start"] = out.index.start_time
    out["days_in_period"] = (out.index.end_time.normalize() - out.index.start_time).days + 1
    out["avg_daily"] = out["litres"] / out["days_recorded"]
    out["per_person"] = out["known"] / out["person_days"]
    return out.reset_index(drop=True)[["start", "litres", "days_recorded", "days_in_period", "avg_daily", "per_person"]]


def weekly_summary(records: pd.DataFrame) -> pd.DataFrame:
    return _period_table(records, "W-SUN")


def monthly_summary(records: pd.DataFrame) -> pd.DataFrame:
    """Monthly totals with the change in average daily use against the previous calendar month.

    Averages are compared, not totals, so a half-recorded month does not look like a saving.
    """
    out = _period_table(records, "M")
    if out.empty:
        return out.assign(change_pct=pd.Series(dtype=float))
    previous = out["start"].shift() == out["start"] - pd.offsets.MonthBegin(1)
    base = out["avg_daily"].shift().where(previous)
    out["change_pct"] = (out["avg_daily"] / base.where(base > 0) - 1) * 100
    return out


def overview(records: pd.DataFrame) -> dict:
    """Headline figures for the dashboard. Averages are per recorded day."""
    if records.empty:
        return {"days": 0}
    months = monthly_summary(records)
    latest = months.iloc[-1]
    return {
        "days": len(records),
        "first": records["date"].min(), "last": records["date"].max(),
        "total": float(records["litres"].sum()),
        "avg_daily": float(records["litres"].mean()),
        "per_person": per_person(records),
        "month": latest["start"], "month_litres": float(latest["litres"]),
        "month_days": int(latest["days_recorded"]), "month_length": int(latest["days_in_period"]),
        "month_change": None if pd.isna(latest["change_pct"]) else float(latest["change_pct"]),
    }

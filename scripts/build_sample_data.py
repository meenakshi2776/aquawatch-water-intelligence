"""Rebuild the files in data/sample.

    git clone https://github.com/AnnaDiMauro/WEUSEDTO-Data data/raw/weusedto
    python scripts/build_sample_data.py data/raw/weusedto/Dataset
"""

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.preprocessing import build_weusedto, synthetic_hourly, synthetic_household  # noqa: E402

OUT = ROOT / "data" / "sample"


def as_upload(dates, litres, occupants, meter_start, note) -> pd.DataFrame:
    return pd.DataFrame({
        "date": dates, "consumption": litres, "unit": "litres",
        "meter_reading": (meter_start + litres.cumsum() / 1000).round(3) if meter_start is not None else None,
        "occupants": occupants, "property_type": "Apartment", "notes": note,
    })


def main(raw_dir: Path) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    daily, hourly = build_weusedto(raw_dir)
    daily.to_csv(OUT / "weusedto_naples_fixtures.csv")
    d = daily.reset_index()
    as_upload(d["date"], d["total_core"], 1, None, "WEUSEDTO, CC BY 4.0").to_csv(
        OUT / "weusedto_naples_daily.csv", index=False)
    hourly.loc["2020-09-08":"2020-10-31"].to_csv(OUT / "weusedto_naples_hourly.csv")

    s = synthetic_household()
    as_upload(s["date"], s["litres"], s["occupants"], 1200.0, "Synthetic").to_csv(
        OUT / "synthetic_household_daily.csv", index=False)
    s.loc[s["event"] != "", ["date", "event"]].to_csv(OUT / "synthetic_household_leaks.csv", index=False)
    synthetic_hourly().to_csv(OUT / "synthetic_household_hourly.csv")
    print(f"WEUSEDTO: {len(daily)} days, {len(hourly)} hours. Synthetic: {len(s)} days.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

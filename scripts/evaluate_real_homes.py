"""Test the methods on two public datasets of real homes and write data/evaluation/real_homes.json.

The datasets are CC BY-SA and are not copied into this repository. Fetch them first:

    git clone --depth 1 https://github.com/rzese/Intra-Domestic-Water-Leaks-Dataset data/raw/leaks
    git clone --depth 1 https://github.com/DAIAD/data data/raw/daiad
    unzip data/raw/leaks/data_cum.zip -d data/raw/leaks
    unzip data/raw/daiad/swm_trialA_clean.zip -d data/raw/daiad
    python scripts/evaluate_real_homes.py data/raw/leaks/data_cum.csv data/raw/daiad/swm_trialA_clean.csv

Half of the homes and half of the labelled days were used while adjusting the methods.
Only the other half is scored here.
"""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.anomaly_detection import SENSITIVITY, analyse, detect_continuous_flow, drip_days  # noqa: E402
from src.forecasting import evaluate  # noqa: E402
from src.preprocessing import read_daiad  # noqa: E402

SIZES = {0: "No leak", 1: "Small, up to 1 L an hour", 2: "Medium, 1 to 10 L an hour", 3: "Large, 10 L an hour or more"}
EXTRA = {"60 L a day for 14 days": (60, 14), "120 L a day for 14 days": (120, 14),
         "200 L a day for 14 days": (200, 14), "400 L in one day": (400, 1)}


def labelled_leaks(path: Path) -> dict:
    data = pd.read_csv(path, header=None).drop_duplicates()
    label = data.iloc[:, -1].to_numpy()
    flow = np.c_[np.zeros(len(data)), data.iloc[:, :-1].to_numpy(float)] * 1000  # 287 five-minute steps, m³ to litres
    hourly = flow.reshape(len(data), 24, 12).sum(axis=2)
    held_out = np.random.default_rng(0).permutation(len(label))[len(label) // 2:]
    hours = pd.date_range("2026-01-01", periods=24, freq="h")
    never, drip = np.zeros(len(held_out), bool), np.zeros(len(held_out), bool)
    for n, i in enumerate(held_out):
        s = pd.Series(hourly[i], index=hours)
        never[n], drip[n] = bool(detect_continuous_flow(s)), bool(drip_days(s))
    y = label[held_out]
    rows = [{"size": name, "days": int((y == k).sum()), "never_stopped_pct": round(100 * never[y == k].mean(), 1),
             "with_drip_check_pct": round(100 * (never | drip)[y == k].mean(), 1)} for k, name in SIZES.items()]
    return {"by_size": rows, "precision_never_stopped_pct": round(100 * (y[never] > 0).mean(), 1),
            "precision_with_drip_pct": round(100 * (y[never | drip] > 0).mean(), 1)}


def test_homes(path: Path) -> dict[str, pd.Series]:
    """Homes with at least 240 complete days and a median of 50 L or more, held-out half only."""
    homes = {k: v for k, v in read_daiad(path).items() if v.notna().sum() >= 240 and v.median() >= 50}
    return {k: v.loc[v.first_valid_index():v.last_valid_index()] for k, v in homes.items()
            if int(hashlib.md5(k.encode()).hexdigest(), 16) % 2}


def as_records(s: pd.Series) -> pd.DataFrame:
    s = s.dropna().tail(260)
    return pd.DataFrame({"date": s.index, "litres": s.to_numpy(), "occupants": np.nan})


def daily_warnings(homes: dict[str, pd.Series]) -> dict:
    out = {}
    for name, cfg in SENSITIVITY.items():
        flags, judged = 0, 0
        extra = {k: [] for k in EXTRA}
        background = {k: [] for k in EXTRA}
        for n, s in enumerate(homes.values()):
            records = as_records(s)
            base = analyse(records, cfg)
            plain = base["flagged"].to_numpy()
            flags, judged = flags + plain.sum(), judged + base["expected"].notna().sum()
            for k, (litres, days) in EXTRA.items():
                i = int(np.random.default_rng([n, litres]).integers(120, 220))
                changed = records.copy()
                changed.loc[i:i + days - 1, "litres"] += litres
                hit = analyse(changed, cfg)["flagged"].to_numpy()[i:i + days]
                extra[k].append(hit.any())
                background[k].append(plain[i:i + days].any())
        out[name] = {"warnings_per_100_days": round(100 * flags / judged, 1),
                     "found_pct": {k: round(100 * np.mean(v)) for k, v in extra.items()},
                     "warned_anyway_pct": {k: round(100 * np.mean(v)) for k, v in background.items()}}
    return out


def forecasts(homes: dict[str, pd.Series]) -> dict:
    wape, mae, weekly, chosen = {}, {}, [], {}
    for s in homes.values():
        ev = evaluate(s.iloc[-364:].loc[s.iloc[-364:].first_valid_index():])
        for row in ev.table.itertuples():
            wape.setdefault(row.Method, []).append(row.WAPE)
            mae.setdefault(row.Method, []).append(row.MAE)
        used = ev.table[ev.table["Chosen"]].iloc[0]
        wape.setdefault("Chosen by the app", []).append(used["WAPE"])
        mae.setdefault("Chosen by the app", []).append(used["MAE"])
        chosen[ev.best] = chosen.get(ev.best, 0) + 1
        weeks = ev.comparison.groupby("origin")[["actual", "predicted"]].agg(["sum", "size"])
        full = weeks[weeks[("actual", "size")] == 7]
        if full[("actual", "sum")].sum() == 0:
            continue
        weekly.append(100 * (full[("actual", "sum")] - full[("predicted", "sum")]).abs().sum() / full[("actual", "sum")].sum())
    return {"mean_wape": {k: round(float(np.mean(v)), 1) for k, v in wape.items()},
            "mean_mae": {k: round(float(np.mean(v)), 1) for k, v in mae.items()},
            "weekly_total_error_pct": round(float(np.mean(weekly)), 1), "weekly_total_homes": len(weekly), "times_chosen": chosen}


def main(leaks: Path, daiad: Path) -> None:
    homes = test_homes(daiad)
    result = {"labelled_leaks": labelled_leaks(leaks),
              "daily": {"homes": len(homes), "median_litres_a_day": round(float(np.median([s.median() for s in homes.values()]))),
                        "warnings": daily_warnings(homes), "forecast": forecasts(homes)}}
    out = ROOT / "data" / "evaluation" / "real_homes.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(out.read_text())


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))

"""Measure the leak check and the forecasts, and write data/evaluation/results.json.

    python scripts/evaluate_models.py
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.anomaly_detection import DetectorSettings, analyse  # noqa: E402
from src.consumption_tracker import daily_series  # noqa: E402
from src.data_loader import load_sample  # noqa: E402
from src.forecasting import BASELINES, evaluate  # noqa: E402
from src.preprocessing import synthetic_household  # noqa: E402

HOMES = range(2000, 2040)  # not used while the methods were being adjusted
LEAKS = {
    "Dripping fittings, about 60 L a day": (14, 60),
    "Running toilet, about 120 L a day": (14, 120),
    "Running toilet, about 200 L a day": (14, 200),
    "Tank overflow, about 400 L": (1, 400),
    "Tank overflow, about 900 L": (1, 900),
}


def home(seed: int, leak: tuple | None = None, start: int = 0) -> pd.DataFrame:
    events = (("leak", start / 240, leak[0], leak[1]),) if leak else ()
    return synthetic_household(days=240, occupants=2 + seed % 5, seed=seed, events=events)


def false_rates() -> dict:
    """Clean homes: flags per 100 judged days, for the full rule and each check alone."""
    names = ("Rolling average and deviation", "Interquartile range", "Isolation Forest", "Seven-day average", "Slow rise")
    totals, judged = dict.fromkeys(("Combined rule", *names), 0), 0
    for seed in HOMES:
        clean = home(seed)
        full = analyse(clean)
        judged += int(full["expected"].notna().sum())
        totals["Combined rule"] += int(full["flagged"].sum())
        single = analyse(clean, DetectorSettings(votes_needed=1))
        for name in names:
            source = full if name in ("Seven-day average", "Slow rise") else single
            totals[name] += int(source["methods"].map(lambda m: name in m).sum())
    return {k: 100 * v / judged for k, v in totals.items()}


def detection() -> list[dict]:
    rows = []
    for label, leak in LEAKS.items():
        delays, hit_days, leak_days = [], 0, 0
        for seed in HOMES:
            start = int(np.random.default_rng(seed).integers(90, 200))
            data = home(seed, leak, start)
            flagged = analyse(data)["flagged"].to_numpy()[data["event"].ne("").to_numpy()]
            hit_days, leak_days = hit_days + flagged.sum(), leak_days + len(flagged)
            if flagged.any():
                delays.append(int(flagged.argmax()) + 1)
        rows.append({"leak": label, "days": leak[0], "found_pct": 100 * len(delays) / len(HOMES),
                     "median_delay": float(np.median(delays)) if delays else None,
                     "leak_days_flagged_pct": round(100 * hit_days / leak_days, 1)})
    return rows


def real_injection() -> dict:
    """Add a one-day 300 L loss to random days of the real flat; the flat's own habits stay as they are."""
    records = load_sample("naples")
    base = analyse(records)
    rng, found = np.random.default_rng(3), 0
    days = rng.choice(np.flatnonzero(base["expected"].notna() & ~base["flagged"]), 60, replace=False)
    for i in days:
        test = records.copy()
        test.loc[i, "litres"] += 300
        found += bool(analyse(test)["flagged"].iloc[i])
    return {"trials": len(days), "found_pct": 100 * found / len(days),
            "days_flagged_without_injection": int(base["flagged"].sum()), "days_judged": int(base["expected"].notna().sum())}


def forecasts() -> tuple[list[dict], dict, dict]:
    summary, tables = [], {}
    for key, label in (("synthetic", "Family of four (synthetic)"), ("naples", "One-person flat (real)")):
        ev = evaluate(daily_series(load_sample(key)))
        chosen = ev.table[ev.table["Chosen"]].iloc[0]
        simple = ev.table[ev.table["Method"].isin(BASELINES)]
        summary.append({"dataset": label, "method": ev.best,
                        "test_days": int(daily_series(load_sample(key)).loc[ev.test_start:].notna().sum()),
                        **{m: round(chosen[m], 1) for m in ("MAE", "RMSE", "WAPE")}, "best_simple": round(simple["MAE"].min(), 1)})
        tables[key] = json.loads(ev.table.round(2).to_json(orient="records"))
    wapes, wins = {}, {}
    for seed in HOMES:
        ev = evaluate(daily_series(home(seed)))
        for _, row in ev.table.iterrows():
            wapes.setdefault(row["Method"], []).append(row["WAPE"])
        wapes.setdefault("Chosen by the app", []).append(ev.table.loc[ev.table["Chosen"], "WAPE"].iloc[0])
        wins[ev.best] = wins.get(ev.best, 0) + 1
    across = {"homes": len(HOMES), "mean_wape": {k: round(float(np.mean(v)), 2) for k, v in wapes.items()}, "times_chosen": wins}
    return summary, tables, across


def main() -> None:
    rates = false_rates()
    summary, tables, across = forecasts()
    results = {
        "detection": {"homes": len(HOMES), "clean_homes": len(HOMES), "by_leak": detection(),
                      "false_per_100": round(rates["Combined rule"], 2),
                      "false_per_100_by_check": {k: round(v, 2) for k, v in rates.items()}, "real_flat": real_injection()},
        "forecast_summary": summary, "forecast_tables": tables, "forecast_across_synthetic_homes": across,
    }
    out = ROOT / "data" / "evaluation" / "results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

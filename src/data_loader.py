"""Read and write CSV files, load the bundled samples, and store records locally."""

from __future__ import annotations

import io
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from .data_validation import _as_records, empty_records
from .utils import LITRES_PER_KL, RECORD_COLUMNS

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = ROOT / "data" / "sample"
MAX_ROWS = 20_000

SAMPLES = {
    "synthetic": {
        "label": "Family of four (synthetic)",
        "file": "synthetic_household_daily.csv",
        "about": "Computer-generated data for a made-up family of four, with leaks added on purpose. "
                 "These are not real measurements.",
    },
    "naples": {
        "label": "One-person flat, Naples (real)",
        "file": "weusedto_naples_daily.csv",
        "about": "Real measurements from one flat in Naples, Italy, 2019–2020. Daily totals derived from the "
                 "WEUSEDTO dataset by Di Mauro et al., CC BY 4.0. The washing machine is not included.",
    },
}

TEMPLATE = (
    "date,consumption,unit,meter_reading,occupants,property_type,notes\n"
    "2026-03-01,480,litres,1520.48,4,Apartment,Replace these example rows with your own\n"
    "2026-03-02,0.51,kilolitres,1520.99,4,Apartment,\n"
)


class FileProblem(ValueError):
    """The file could not be read; the message is safe to show to the user."""


def read_csv_bytes(content: bytes) -> pd.DataFrame:
    """Read a CSV as text so that validation sees exactly what the user typed."""
    if not content.strip():
        raise FileProblem("The file is empty.")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise FileProblem("The file is not readable text. Save it as CSV and upload it again.")
    if "\x00" in text:
        raise FileProblem("This looks like a spreadsheet, not a CSV. In Excel choose Save As, then CSV.")
    header = text.lstrip().splitlines()[0]
    sep = max(",;\t", key=header.count)
    try:
        frame = pd.read_csv(io.StringIO(text), sep=sep, dtype=str, keep_default_na=False,
                            skip_blank_lines=False, index_col=False, on_bad_lines="error")
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise FileProblem(f"The file could not be read as CSV: {exc}") from exc
    if len(frame) > MAX_ROWS:
        raise FileProblem(f"The file has {len(frame):,} rows. The limit is {MAX_ROWS:,}.")
    return frame


def records_to_csv(records: pd.DataFrame) -> str:
    """Export in the same layout as the upload template, so files can be re-imported."""
    out = pd.DataFrame({
        "date": records["date"].dt.strftime("%Y-%m-%d"),
        "consumption": records["litres"].round(3),
        "unit": "litres",
        "meter_reading": records["meter_reading_kl"],
        "occupants": records["occupants"].astype("Int64"),
        "property_type": records["property_type"],
        "notes": records["notes"].map(_safe_cell),
    })
    if records["leak_check"].notna().any():
        out["leak_check"] = records["leak_check"]
    return out.to_csv(index=False)


def _safe_cell(value: object) -> object:
    """Stop spreadsheet programs from running a note as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def load_sample(key: str) -> pd.DataFrame:
    raw = pd.read_csv(SAMPLE_DIR / SAMPLES[key]["file"], parse_dates=["date"])
    factor = raw["unit"].map({"litres": 1.0, "kilolitres": LITRES_PER_KL})
    raw["litres"] = raw["consumption"] * factor
    raw["meter_reading_kl"] = raw["meter_reading"]
    return _as_records(raw)


def storage_path() -> Path | None:
    value = os.environ.get("AQUAWATCH_DB_PATH", "").strip()
    return Path(value) if value else None


def load_saved(path: Path) -> pd.DataFrame:
    if not path.exists():
        return empty_records()
    with closing(sqlite3.connect(path)) as conn:
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='records'").fetchone()
        if not exists:
            return empty_records()
        table = pd.read_sql("SELECT * FROM records", conn, parse_dates=["date"])
    return _as_records(table) if len(table) else empty_records()


def save_records(path: Path, records: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = records[RECORD_COLUMNS].copy()
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    with closing(sqlite3.connect(path)) as conn, conn:
        out.to_sql("records", conn, if_exists="replace", index=False)

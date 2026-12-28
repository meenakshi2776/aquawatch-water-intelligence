"""Check an uploaded table and report every problem before anything is imported.

Nothing is changed silently: each correction, exclusion or fill is returned as an
`Issue` naming the row, the column, what was wrong and what will happen to it.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .utils import LEAK, NOT_A_LEAK, PROPERTY_TYPES, RECORD_COLUMNS, normalise_unit, to_litres

REQUIRED = ("date", "consumption")
OPTIONAL = ("unit", "meter_reading", "occupants", "property_type", "notes", "leak_check")

DATE_FORMATS = {
    "Year-month-day (2026-03-31)": ("%Y-%m-%d", "%Y/%m/%d"),
    "Day-month-year (31-03-2026)": ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y"),
    "Month-day-year (03-31-2026)": ("%m-%d-%Y", "%m/%d/%Y"),
}
MISSING_POLICIES = ("Leave the day out", "Fill with my typical day (median)")
DUPLICATE_POLICIES = ("Keep the first", "Keep the last", "Add them together")

_MISSING_TEXT = {"", "na", "n/a", "nan", "null", "none", "-"}
_UNIT_MIXUP_FACTOR = 20


@dataclass
class Issue:
    row: int | None      # row number as seen in a spreadsheet (header is row 1)
    column: str
    level: str           # "error": row left out; "warning": please check; "info": handled as chosen
    problem: str
    action: str


@dataclass
class ValidationResult:
    records: pd.DataFrame
    issues: list[Issue] = field(default_factory=list)
    rows_read: int = 0
    fatal: str | None = None

    @property
    def ok(self) -> bool:
        return self.fatal is None and not self.records.empty

    def count(self, level: str) -> int:
        return sum(i.level == level for i in self.issues)

    def issues_table(self) -> pd.DataFrame:
        return pd.DataFrame(
            [(i.row, i.column, i.level.capitalize(), i.problem, i.action) for i in self.issues],
            columns=["Row", "Column", "Level", "Problem", "What happens"],
        )


def empty_records() -> pd.DataFrame:
    return pd.DataFrame({
        "date": pd.Series(dtype="datetime64[ns]"),
        "litres": pd.Series(dtype="float64"),
        "meter_reading_kl": pd.Series(dtype="float64"),
        "occupants": pd.Series(dtype="float64"),
        "property_type": pd.Series(dtype="object"),
        "notes": pd.Series(dtype="object"),
        "leak_check": pd.Series(dtype="object"),
    })


def _text(value: object) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)) or value is pd.NA:
        return ""
    text = str(value).strip()
    return "" if text.lower() in _MISSING_TEXT else text


def _number(text: str) -> float | None:
    try:
        value = float(text.replace(",", ""))
    except ValueError:
        return None
    return value if np.isfinite(value) else None


def parse_date(text: str, formats: tuple[str, ...]) -> dt.date | None:
    for fmt in formats:
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def guess_date_format(values: pd.Series) -> str:
    """Suggest the format that reads the most rows. The user can override it."""
    texts = [_text(v) for v in values.head(500)]
    texts = [t for t in texts if t]
    scores = {name: sum(parse_date(t, f) is not None for t in texts) for name, f in DATE_FORMATS.items()}
    return max(scores, key=scores.get)  # ties go to the earlier entry


def ambiguous_dates(values: pd.Series) -> bool:
    """True when day-first and month-first both read every date, differently."""
    dmy, mdy = list(DATE_FORMATS.values())[1:]
    texts = [t for t in (_text(v) for v in values) if t]
    pairs = [(parse_date(t, dmy), parse_date(t, mdy)) for t in texts]
    return bool(pairs) and all(a and b for a, b in pairs) and any(a != b for a, b in pairs)


def normalise_columns(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out.columns = [str(c).strip().lower().replace(" ", "_") for c in out.columns]
    return out


def validate_records(
    frame: pd.DataFrame,
    date_format: str = "Year-month-day (2026-03-31)",
    default_unit: str = "litres",
    missing_policy: str = MISSING_POLICIES[0],
    duplicate_policy: str = DUPLICATE_POLICIES[0],
    today: dt.date | None = None,
) -> ValidationResult:
    """Validate raw text rows and return clean daily records plus every issue found."""
    today = today or dt.date.today()
    raw = normalise_columns(frame)
    result = ValidationResult(records=empty_records(), rows_read=len(raw))
    issues = result.issues

    if raw.columns.duplicated().any():
        names = ", ".join(sorted(set(raw.columns[raw.columns.duplicated()])))
        result.fatal = f"These columns appear more than once: {names}. Rename or remove the extra ones."
        return result
    missing_cols = [c for c in REQUIRED if c not in raw.columns]
    if missing_cols:
        found = ", ".join(raw.columns) or "none"
        result.fatal = (
            f"Missing required column: {', '.join(missing_cols)}. Columns found: {found}. "
            "Rename your columns to match the template."
        )
        return result
    if raw.empty:
        result.fatal = "The file has column names but no rows of data."
        return result

    for col in raw.columns:
        if col not in REQUIRED + OPTIONAL:
            issues.append(Issue(None, col, "info", "Column is not used by AquaWatch", "Ignored"))
    if "unit" not in raw.columns:
        issues.append(Issue(None, "unit", "info", "No unit column", f"Every value is read as {default_unit}"))

    formats = DATE_FORMATS[date_format]
    rows: list[dict] = []
    for pos, record in enumerate(raw.to_dict("records")):
        line = pos + 2
        cells = {c: _text(record.get(c)) for c in REQUIRED + OPTIONAL}
        if not any(cells.values()):
            issues.append(Issue(line, "all", "info", "Empty row", "Skipped"))
            continue

        errors_before = result.count("error")

        def error(column: str, problem: str) -> None:
            issues.append(Issue(line, column, "error", problem, "Row left out"))

        day = None
        if not cells["date"]:
            error("date", "Date is missing")
        else:
            day = parse_date(cells["date"], formats)
            if day is None:
                error("date", f"'{cells['date']}' is not a real date in the chosen format")
            elif day > today:
                error("date", f"{day:%d %b %Y} is in the future")
            elif day.year < 1990:
                error("date", f"{day:%d %b %Y} is too far in the past")

        unit = default_unit
        if cells["unit"]:
            unit = normalise_unit(cells["unit"])
            if unit is None:
                error("unit", f"'{cells['unit']}' is not litres or kilolitres")

        litres = np.nan
        if cells["consumption"]:
            value = _number(cells["consumption"])
            if value is None:
                error("consumption", f"'{cells['consumption']}' is not a number")
            elif value < 0:
                error("consumption", f"{value:g} is negative")
            elif unit:
                litres = to_litres(value, unit)

        optional: dict[str, float] = {}
        for col, label in (("meter_reading", "Meter reading"), ("occupants", "Occupants")):
            optional[col] = np.nan
            if not cells[col]:
                continue
            value = _number(cells[col])
            if value is None or value < 0 or (col == "occupants" and (value < 1 or value != int(value))):
                rule = "a whole number of 1 or more" if col == "occupants" else "a number of 0 or more"
                issues.append(Issue(line, col, "warning", f"{label} '{cells[col]}' is not {rule}",
                                    "Row kept, this value left blank"))
            else:
                optional[col] = value

        kind = None
        if cells["property_type"]:
            kind = next((p for p in PROPERTY_TYPES if p.lower() == cells["property_type"].lower()), None)
            if kind is None:
                kind = "Other"
                issues.append(Issue(line, "property_type", "warning",
                                    f"'{cells['property_type']}' is not a listed property type", "Recorded as Other"))

        found = None
        if cells["leak_check"]:
            found = next((c for c in (LEAK, NOT_A_LEAK) if c.lower() == cells["leak_check"].lower()), None)
            if found is None:
                issues.append(Issue(line, "leak_check", "warning", f"'{cells['leak_check']}' is not '{LEAK}' or '{NOT_A_LEAK}'",
                                    "Row kept, this value left blank"))

        if result.count("error") > errors_before:
            continue
        rows.append({
            "line": line, "date": pd.Timestamp(day), "litres": litres,
            "meter_reading_kl": optional["meter_reading"], "occupants": optional["occupants"],
            "property_type": kind, "notes": cells["notes"], "leak_check": found,
        })

    if not rows:
        result.fatal = "No usable rows were found. See the problems listed below."
        return result

    table = pd.DataFrame(rows)
    table = _resolve_duplicates(table, duplicate_policy, issues)
    table = _resolve_missing(table, missing_policy, issues)
    _flag_suspicious(table, issues)

    issues.sort(key=lambda i: (i.row is not None, i.row or 0))
    if table.empty:
        result.fatal = "No usable rows were found. See the problems listed below."
        return result
    result.records = _as_records(table)
    return result


def _as_records(table: pd.DataFrame) -> pd.DataFrame:
    out = table.reindex(columns=RECORD_COLUMNS).sort_values("date").reset_index(drop=True)
    out["date"] = out["date"].astype("datetime64[ns]")
    for col in ("litres", "meter_reading_kl", "occupants"):
        out[col] = out[col].astype("float64")
    for col in ("property_type", "notes", "leak_check"):
        out[col] = out[col].astype("object").where(out[col].notna(), None)
    return out


def _resolve_duplicates(table: pd.DataFrame, policy: str, issues: list[Issue]) -> pd.DataFrame:
    kept = []
    for day, group in table.groupby("date", sort=True):
        if len(group) == 1:
            kept.append(group.iloc[0].to_dict())
            continue
        lines = ", ".join(str(n) for n in group["line"])
        same = group["litres"].nunique(dropna=False) == 1
        if same:
            row, action = group.iloc[0].to_dict(), f"Kept row {group['line'].iloc[0]}"
            problem = f"{day:%d %b %Y} is repeated with the same value (rows {lines})"
        else:
            problem = f"{day:%d %b %Y} has different values (rows {lines})"
            filled = group.dropna(subset=["litres"])
            if policy == "Add them together":
                row = filled.iloc[-1].to_dict()
                row["litres"] = filled["litres"].sum()
                action = f"Added together: {row['litres']:,.0f} L"
            else:
                row = filled.iloc[0 if policy == "Keep the first" else -1].to_dict()
                action = f"Kept row {row['line']}"
        issues.append(Issue(int(group["line"].iloc[1]), "date", "warning", problem, action))
        kept.append(row)
    return pd.DataFrame(kept, columns=table.columns)


def _resolve_missing(table: pd.DataFrame, policy: str, issues: list[Issue]) -> pd.DataFrame:
    gaps = table["litres"].isna()
    if not gaps.any():
        return table
    table = table.copy()
    typical = table["litres"].median()
    fill = policy == MISSING_POLICIES[1] and pd.notna(typical)
    for idx in table.index[gaps]:
        action = f"Filled with {typical:,.0f} L and marked as estimated" if fill else "Day left out"
        issues.append(Issue(int(table.at[idx, "line"]), "consumption", "warning", "Consumption is missing", action))
        if fill:
            note = table.at[idx, "notes"]
            table.at[idx, "litres"] = typical
            table.at[idx, "notes"] = f"{note} [Estimated: value missing in upload]".strip()
    return table if fill else table[~gaps]


def _flag_suspicious(table: pd.DataFrame, issues: list[Issue]) -> None:
    if len(table) >= 5:
        typical = table.loc[table["litres"] > 0, "litres"].median()
        for _, row in table[table["litres"] > _UNIT_MIXUP_FACTOR * typical].iterrows():
            issues.append(Issue(int(row["line"]), "consumption", "warning",
                                f"{row['litres']:,.0f} L is over {_UNIT_MIXUP_FACTOR} times your typical day",
                                "Kept. Check whether the unit is right"))
    readings = table.dropna(subset=["meter_reading_kl"]).sort_values("date")
    falls = readings["meter_reading_kl"].diff() < 0
    for _, row in readings[falls].iterrows():
        issues.append(Issue(int(row["line"]), "meter_reading", "warning",
                            "Meter reading is lower than on the previous date",
                            "Kept. Check for a typing mistake or a replaced meter"))

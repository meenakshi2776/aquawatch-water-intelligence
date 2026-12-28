"""Pack a visitor's records and settings into text, and read them back safely.

The text is stored in the visitor's own browser. It is treated as untrusted when it
comes back: records go through the same checks as an uploaded file.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import pandas as pd

from .billing import Slab, Tariff, TariffError
from .data_loader import FileProblem, read_csv_bytes, records_to_csv
from .data_validation import empty_records, validate_records
from .household_estimator import Household, UseRates, estimate_household

FORMAT = 1


@dataclass
class Backup:
    records: pd.DataFrame
    tariff: Tariff | None = None
    household: Household | None = None
    rates: UseRates | None = None


def pack(records: pd.DataFrame, tariff: Tariff | None, household: Household | None, rates: UseRates | None) -> str:
    return json.dumps({
        "format": FORMAT, "records": records_to_csv(records) if len(records) else "",
        "tariff": asdict(tariff) if tariff else None,
        "household": asdict(household) if household else None, "rates": asdict(rates) if rates else None,
    })


def unpack(text: str) -> Backup | None:
    """None when there is nothing usable. A damaged setting is dropped without losing the records."""
    try:
        data = json.loads(text)
        if data["format"] != FORMAT:
            return None
        records = empty_records()
        if data["records"]:
            records = validate_records(read_csv_bytes(data["records"].encode())).records
    except (ValueError, KeyError, TypeError, AttributeError, FileProblem):
        return None
    out = Backup(records)
    try:
        if t := data.get("tariff"):
            out.tariff = Tariff(**{**t, "slabs": tuple(Slab(**s) for s in t["slabs"])})
    except (TypeError, KeyError, TariffError):
        out.tariff = None
    try:
        if data.get("household") and data.get("rates"):
            home, rates = Household(**data["household"]), UseRates(**data["rates"])
            estimate_household(home, rates)
            out.household, out.rates = home, rates
    except (TypeError, ValueError):
        out.household = out.rates = None
    return out

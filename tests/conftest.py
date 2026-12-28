import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data_validation import _as_records  # noqa: E402


@pytest.fixture
def make_records():
    def build(litres, start="2026-01-01", occupants=None):
        n = len(litres)
        return _as_records(pd.DataFrame({
            "date": pd.date_range(start, periods=n), "litres": np.asarray(litres, float), "meter_reading_kl": np.nan,
            "occupants": np.nan if occupants is None else occupants, "property_type": None, "notes": ""}))
    return build


@pytest.fixture
def steady():
    """Sixty ordinary days around 400 L."""
    return np.random.default_rng(1).normal(400, 25, 60).round()

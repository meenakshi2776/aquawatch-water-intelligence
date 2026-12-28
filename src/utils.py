"""Shared constants, unit conversion and formatting."""

from __future__ import annotations

import math

APP_NAME = "AquaWatch"
FULL_NAME = "AquaWatch – Smart Water Consumption & Leakage Detection Intelligence Platform"
TAGLINE = "Track Water. Detect Unusual Usage. Reduce Water Waste."
AUTHOR = "Meenakshi Singanamala"
REPO_URL = "https://github.com/meenakshi2776/aquawatch-water-intelligence"

LITRES_PER_KL = 1000.0
UNITS = ("litres", "kilolitres")
_UNIT_ALIASES = {
    "l": "litres", "litre": "litres", "litres": "litres", "liter": "litres", "liters": "litres",
    "kl": "kilolitres", "kilolitre": "kilolitres", "kilolitres": "kilolitres",
    "kiloliter": "kilolitres", "kiloliters": "kilolitres", "m3": "kilolitres", "m³": "kilolitres",
}

PROPERTY_TYPES = (
    "House", "Apartment", "Hostel or PG", "Small business", "School or institution", "Other",
)

# Column order of the table every module works on: one row per calendar day.
RECORD_COLUMNS = ["date", "litres", "meter_reading_kl", "occupants", "property_type", "notes", "leak_check"]

LEAK, NOT_A_LEAK = "Leak", "Not a leak"  # what the user found after checking a warning

# Urban supply norm used by Indian planning agencies (CPHEEO / MoHUA). It is a
# planning figure, not a limit, so the app only uses it as a reference line.
URBAN_NORM_LPCD = 135


def normalise_unit(unit: object) -> str | None:
    """Return 'litres' or 'kilolitres', or None when the unit is not recognised."""
    if unit is None or (isinstance(unit, float) and math.isnan(unit)):
        return None
    return _UNIT_ALIASES.get(str(unit).strip().lower())


def to_litres(value: float, unit: str) -> float:
    name = normalise_unit(unit)
    if name is None:
        raise ValueError(f"Unknown unit '{unit}'. Use litres or kilolitres.")
    return float(value) * (LITRES_PER_KL if name == "kilolitres" else 1.0)


def from_litres(litres: float, unit: str) -> float:
    return float(litres) / to_litres(1.0, unit)


def is_missing(value: object) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def fmt_litres(litres: float | None) -> str:
    """Readable volume: litres up to 10,000, kilolitres above that."""
    if is_missing(litres):
        return "–"
    if abs(litres) >= 10_000:
        return f"{litres / LITRES_PER_KL:,.1f} kL"
    if 0 < abs(litres) < 10:
        return f"{litres:,.1f} L"
    return f"{litres:,.0f} L"


def fmt_money(amount: float | None, symbol: str = "₹") -> str:
    return "–" if is_missing(amount) else f"{symbol}{amount:,.2f}"


def fmt_pct(value: float | None, signed: bool = True) -> str:
    if is_missing(value):
        return "–"
    return f"{value:+.0f}%" if signed else f"{value:.0f}%"

"""Turn records and household answers into advice, with the evidence behind each item."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .consumption_tracker import monthly_summary, per_person
from .household_estimator import Household, HouseholdEstimate, UseRates
from .utils import URBAN_NORM_LPCD, fmt_litres

AREAS = ("Leak prevention", "Bathroom", "Kitchen", "Laundry", "Garden", "Water storage", "Rainwater harvesting")


@dataclass
class Advice:
    area: str
    title: str
    detail: str
    because: str                      # the evidence, or "" for general good practice
    saving_l_per_day: float | None = None

    @property
    def personal(self) -> bool:
        return bool(self.because)


def advise(records: pd.DataFrame, alerts: pd.DataFrame, home: Household | None = None,
           estimate: HouseholdEstimate | None = None, rates: UseRates = UseRates()) -> list[Advice]:
    """Personal advice first (largest saving first), then general practice for the areas left."""
    out: list[Advice] = []
    if len(records):
        out += _from_records(records, alerts)
    if home is not None and estimate is not None:
        out += _from_household(records, home, estimate, rates)
    covered = {a.area for a in out}
    order = {area: i for i, area in enumerate(AREAS)}
    out.sort(key=lambda a: (-(a.saving_l_per_day or 0), order[a.area]))
    leaks_first = [a for a in out if a.area == "Leak prevention"] + [a for a in out if a.area != "Leak prevention"]
    return leaks_first + [a for a in _GENERAL if a.area not in covered]


def _from_records(records: pd.DataFrame, alerts: pd.DataFrame) -> list[Advice]:
    out = []
    last = records["date"].max()
    recent = alerts[alerts["date"] > last - pd.Timedelta(days=30)] if len(alerts) else alerts
    if len(recent):
        extra = recent["extra_litres"].sum()
        out.append(Advice(
            "Leak prevention", "Do the overnight meter test",
            "Note the meter at bedtime, use no water overnight, and read it again in the morning. If it moved, check toilets, "
            "the tank float valve and outdoor taps, then call a plumber.",
            f"{len(recent)} unusually high day{'s' if len(recent) > 1 else ''} in your last 30 days, "
            f"about {fmt_litres(extra)} above expected in total."))

    person = per_person(records.tail(60))
    if person and person > URBAN_NORM_LPCD:
        gap = person - URBAN_NORM_LPCD
        people = records["occupants"].dropna().iloc[-1]
        out.append(Advice(
            "Bathroom", "Start with bathing and flushing, usually the largest uses",
            "Bathe with a bucket or keep showers under 5 minutes, fit an aerator on the basin tap, and use the "
            "half flush where there is one.",
            f"Your home uses about {person:.0f} L per person per day. Indian cities plan for {URBAN_NORM_LPCD} L.",
            gap * people * 0.5))

    tail = records.tail(90)
    weekend = tail["date"].dt.dayofweek >= 5
    if weekend.sum() >= 6 and (~weekend).sum() >= 15:
        we, wd = tail.loc[weekend, "litres"].mean(), tail.loc[~weekend, "litres"].mean()
        if wd > 0 and we > 1.12 * wd:
            out.append(Advice(
                "Laundry", "Combine weekend washing into full loads",
                "Run the machine only when it is full, and reuse the last rinse water for floors or the bathroom.",
                f"Your weekend days average {fmt_litres(we)}, {100 * (we / wd - 1):.0f}% more than weekdays."))

    months = monthly_summary(records)
    full = months[months["days_recorded"] >= 0.8 * months["days_in_period"]]
    if len(full) and full.iloc[-1]["change_pct"] > 10:
        row = full.iloc[-1]
        out.append(Advice(
            "Water storage", "Check that the overhead tank is not overflowing",
            "Watch the tank through one full fill. If water leaves by the overflow pipe, replace the float valve or "
            "fit a level alarm on the pump.",
            f"Average daily use in {row['start']:%B %Y} was {row['change_pct']:.0f}% higher than the month before."))
    return out


def _from_household(records: pd.DataFrame, home: Household, est: HouseholdEstimate, rates: UseRates) -> list[Advice]:
    out = []
    if home.shower_share > 0 and home.shower_minutes > 5:
        saved = (home.occupants * home.baths_per_person_day * home.shower_share
                 * (home.shower_minutes - 5) * rates.shower_l_per_min)
        out.append(Advice("Bathroom", "Shorten showers to 5 minutes",
                          "A timer or a single song is enough of a reminder. A low-flow showerhead saves more.",
                          f"You entered {home.shower_minutes:g}-minute showers.", saved))
    if rates.toilet_flush_l > 6:
        saved = home.occupants * home.flushes_per_person_day * (rates.toilet_flush_l - 6)
        out.append(Advice("Bathroom", "Reduce the flush volume",
                          "Fit a dual-flush valve, or place a sealed, filled bottle in the cistern away from the moving parts.",
                          f"You entered {rates.toilet_flush_l:g} L per flush. Newer cisterns use 6 L or less.", saved))
    if home.dish_sessions_per_day >= 2:
        saved = home.dish_sessions_per_day * rates.dish_hand_wash_l * 0.3
        out.append(Advice("Kitchen", "Wash dishes in a filled basin, not under a running tap",
                          "Scrape and soak first, wash in one basin and rinse in another. Water plants with the "
                          "water used to rinse vegetables.",
                          f"You entered {home.dish_sessions_per_day:g} dishwashing sessions a day. "
                          "The saving assumes 30% less water each time.", saved))
    if home.litres_per_load > 60 and home.washing_loads_per_week > 0:
        saved = home.washing_loads_per_week / 7 * (home.litres_per_load - 50)
        out.append(Advice("Laundry", "Use the eco programme, and compare water ratings when you replace the machine",
                          "Many front-loading machines use about 50 L per load.",
                          f"You entered {home.litres_per_load:g} L per load, {home.washing_loads_per_week:g} loads a week.", saved))
    if home.garden_minutes_per_week > 0:
        out.append(Advice("Garden", "Water early or late, with a can or drip line instead of a hose",
                          "Less water evaporates before 8 am and after sunset. Mulch keeps soil damp for longer.",
                          f"Your hose use comes to about {fmt_litres(est.by_activity['Garden'])} a day. "
                          "The saving assumes you halve it.", est.by_activity["Garden"] / 2))
    if home.garden_minutes_per_week > 0 or home.vehicle_washes_per_week > 0:
        outdoor = est.by_activity["Garden"] + est.by_activity["Vehicle washing"]
        out.append(Advice("Rainwater harvesting", "Collect roof water for the garden and washing vehicles",
                          "Each square metre of roof yields about 0.8 L for every millimetre of rain. A covered drum "
                          "under a downpipe is a cheap start. Discard the first flow after a dry spell.",
                          f"You use about {fmt_litres(outdoor)} a day outdoors, where drinking quality is not needed."))
    if len(records) >= 14:
        actual = records.tail(30)["litres"].mean()
        if actual > 1.25 * est.daily:
            out.append(Advice("Leak prevention", "Look for use you have not listed",
                              "Do the meter test, and check whether anything was left out of the household estimate.",
                              f"Your records average {fmt_litres(actual)} a day, but your answers add up to "
                              f"{fmt_litres(est.daily)}."))
    return out


_GENERAL = [
    Advice("Leak prevention", "Test each toilet twice a year",
           "Put a few drops of food colouring in the cistern and wait 15 minutes without flushing. Colour in the bowl "
           "means the flap valve leaks.", ""),
    Advice("Bathroom", "Turn the tap off while brushing or lathering",
           "An ordinary tap releases several litres every minute.", ""),
    Advice("Kitchen", "Soak dishes before washing and reuse rinse water",
           "Water from rinsing rice and vegetables is suitable for plants.", ""),
    Advice("Laundry", "Wash full loads only", "Two half loads use far more water than one full load.", ""),
    Advice("Garden", "Water plants early in the morning or after sunset",
           "Group plants with similar needs, and mulch the soil.", ""),
    Advice("Water storage", "Clean and inspect the tank every six months",
           "Check the float valve, lid and joints, and look for damp patches below the tank.", ""),
    Advice("Rainwater harvesting", "Find out whether your roof can feed a drum or recharge pit",
           "A 50 m² roof can yield about 40 L for each millimetre of rain. Several Indian states and cities have rules "
           "or rebates, so ask your water board.", ""),
]

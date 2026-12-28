"""Estimate how much water a home needs from its habits.

The per-use volumes are typical planning values, not measurements of the user's home.
They are all visible and editable in the app.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

DAYS_IN_MONTH = 30


@dataclass(frozen=True)
class UseRates:
    bucket_bath_l: float = 20.0         # one bucket plus a little extra
    shower_l_per_min: float = 9.0       # ordinary showerhead; low-flow heads use about 6
    toilet_flush_l: float = 6.0         # older cisterns use 9 to 13
    hand_tap_l_per_person: float = 12.0 # hand washing, brushing, face washing per day
    drinking_cooking_l_per_person: float = 6.0
    dish_hand_wash_l: float = 25.0      # one session at the sink
    dishwasher_l: float = 12.0
    garden_l_per_min: float = 12.0      # ordinary hose
    bathroom_clean_l: float = 15.0      # one bathroom, one cleaning


@dataclass(frozen=True)
class Household:
    occupants: int = 4
    bathrooms: int = 2
    baths_per_person_day: float = 1.0
    shower_share: float = 0.0           # share of baths that are showers, 0 to 1
    shower_minutes: float = 6.0
    flushes_per_person_day: float = 5.0
    bathroom_cleans_per_week: float = 2.0
    washing_loads_per_week: float = 4.0
    litres_per_load: float = 70.0
    dish_sessions_per_day: float = 2.0
    dishwasher_runs_per_week: float = 0.0
    garden_minutes_per_week: float = 0.0
    floor_cleaning_l_per_day: float = 10.0
    vehicle_washes_per_week: float = 0.0
    litres_per_vehicle_wash: float = 60.0
    other_l_per_day: float = 0.0


@dataclass
class HouseholdEstimate:
    by_activity: dict[str, float]   # litres per day
    occupants: int

    @property
    def daily(self) -> float:
        return sum(self.by_activity.values())

    @property
    def monthly(self) -> float:
        return self.daily * DAYS_IN_MONTH

    @property
    def per_person(self) -> float:
        return self.daily / self.occupants


def estimate_household(home: Household, rates: UseRates = UseRates()) -> HouseholdEstimate:
    if home.occupants < 1:
        raise ValueError("Enter at least 1 occupant.")
    if any(v < 0 for v in (*asdict(home).values(), *asdict(rates).values())):
        raise ValueError("Values cannot be negative.")
    if home.shower_share > 1:
        raise ValueError("The share of showers must be between 0 and 1.")
    n, week = home.occupants, 7
    baths = n * home.baths_per_person_day
    return HouseholdEstimate(occupants=n, by_activity={
        "Bathing": baths * (home.shower_share * home.shower_minutes * rates.shower_l_per_min
                            + (1 - home.shower_share) * rates.bucket_bath_l),
        "Toilet": n * home.flushes_per_person_day * rates.toilet_flush_l,
        "Hand and face washing": n * rates.hand_tap_l_per_person,
        "Kitchen": n * rates.drinking_cooking_l_per_person + home.dish_sessions_per_day * rates.dish_hand_wash_l
                   + home.dishwasher_runs_per_week * rates.dishwasher_l / week,
        "Laundry": home.washing_loads_per_week * home.litres_per_load / week,
        "Cleaning": home.floor_cleaning_l_per_day
                    + home.bathrooms * home.bathroom_cleans_per_week * rates.bathroom_clean_l / week,
        "Garden": home.garden_minutes_per_week * rates.garden_l_per_min / week,
        "Vehicle washing": home.vehicle_washes_per_week * home.litres_per_vehicle_wash / week,
        "Other": home.other_l_per_day,
    })

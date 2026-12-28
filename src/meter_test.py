"""Overnight meter test: two readings with no water used in between.

This finds leaks that are far too small to see in daily totals, needs no equipment
beyond the ordinary meter, and is the best check a resident can do alone.
"""

from __future__ import annotations

from dataclasses import dataclass

from .utils import LITRES_PER_KL

SMALL, MEDIUM = 1.0, 10.0  # litres an hour; the size classes used by Zese et al. (2021)


class MeterTestError(ValueError):
    """The readings cannot be used; the message is safe to show to the user."""


@dataclass(frozen=True)
class MeterTest:
    litres: float
    hours: float
    step_litres: float  # smallest change the meter can show

    @property
    def litres_per_hour(self) -> float:
        return self.litres / self.hours

    @property
    def litres_per_day(self) -> float:
        return self.litres_per_hour * 24

    @property
    def smallest_visible(self) -> float:
        """Slowest leak, in litres an hour, that would have moved the meter by one step."""
        return self.step_litres / self.hours

    @property
    def size(self) -> str:
        if self.litres < self.step_litres * 0.999:
            return "none"
        if self.litres_per_hour <= SMALL:
            return "small"
        return "medium" if self.litres_per_hour < MEDIUM else "large"


def run_meter_test(first_kl: float, second_kl: float, hours: float, step_litres: float = 1.0) -> MeterTest:
    if hours < 0.5:
        raise MeterTestError("Leave at least 30 minutes between the readings. Overnight is best.")
    if hours > 72:
        raise MeterTestError("Use readings no more than 3 days apart.")
    if second_kl < first_kl:
        raise MeterTestError("The second reading is lower than the first. Check both numbers.")
    return MeterTest(round((second_kl - first_kl) * LITRES_PER_KL, 3), hours, step_litres)

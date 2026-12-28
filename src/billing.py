"""Water bill estimate from a tariff the user enters. No city's rates are built in."""

from __future__ import annotations

from dataclasses import dataclass, field

DAYS_PER_MONTH = 30.4375


class TariffError(ValueError):
    """The tariff is inconsistent; the message is safe to show to the user."""


@dataclass(frozen=True)
class Slab:
    upto_kl: float | None   # monthly upper limit in kL; None means "and above"
    rate: float             # price per kL


@dataclass(frozen=True)
class Tariff:
    slabs: tuple[Slab, ...]                 # a flat rate is a single open-ended slab
    fixed_per_month: float = 0.0
    additional: float = 0.0                 # one amount per bill
    surcharge_pct: float = 0.0              # e.g. sewerage, charged on the water amount
    whole_volume_at_top_rate: bool = False  # some boards charge every kL at the slab reached

    def __post_init__(self) -> None:
        if not self.slabs:
            raise TariffError("Enter at least one rate.")
        if any(s.rate < 0 for s in self.slabs) or min(self.fixed_per_month, self.additional, self.surcharge_pct) < 0:
            raise TariffError("Rates and charges cannot be negative.")
        limits = [s.upto_kl for s in self.slabs]
        if any(limit is None for limit in limits[:-1]):
            raise TariffError("Only the last slab can be left without an upper limit.")
        if limits[-1] is not None:
            raise TariffError("Leave the upper limit of the last slab empty so that it covers all higher use.")
        finite = limits[:-1]
        if any(limit <= 0 for limit in finite) or any(b <= a for a, b in zip(finite, finite[1:])):
            raise TariffError("Slab limits must be above 0 and increase from one row to the next.")

    @classmethod
    def flat(cls, rate: float, **charges) -> "Tariff":
        return cls(slabs=(Slab(None, rate),), **charges)


@dataclass
class Bill:
    consumption_kl: float
    days: int
    lines: list[dict] = field(default_factory=list)  # slab, kl, rate, amount
    water: float = 0.0
    fixed: float = 0.0
    surcharge: float = 0.0
    additional: float = 0.0

    @property
    def total(self) -> float:
        return self.water + self.fixed + self.surcharge + self.additional


def estimate_bill(consumption_kl: float, tariff: Tariff, days: int = 30) -> Bill:
    """Apply the tariff. Monthly slab limits and fixed charges scale with the billing period.

    28 to 31 days count as exactly one month, so a normal monthly bill is not pro-rated.
    """
    if consumption_kl < 0:
        raise TariffError("Consumption cannot be negative.")
    if days < 1:
        raise TariffError("The billing period must be at least 1 day.")
    months = 1.0 if 28 <= days <= 31 else round(days / DAYS_PER_MONTH, 1) if days > 31 else days / DAYS_PER_MONTH
    bill = Bill(consumption_kl, days)
    lower = 0.0
    for slab in tariff.slabs:
        upper = float("inf") if slab.upto_kl is None else slab.upto_kl * months
        used = max(0.0, min(consumption_kl, upper) - lower)
        name = f"Above {lower:g} kL" if upper == float("inf") else f"{lower:g} to {upper:g} kL"
        if len(tariff.slabs) == 1:
            name = "All use"
        if tariff.whole_volume_at_top_rate:
            reached = consumption_kl > lower or (lower == 0 and consumption_kl == 0)
            used = consumption_kl if reached and consumption_kl <= upper else 0.0
        if used > 0:
            bill.lines.append({"slab": name, "kl": used, "rate": slab.rate, "amount": used * slab.rate})
        lower = upper
    bill.water = sum(line["amount"] for line in bill.lines)
    bill.fixed = tariff.fixed_per_month * months
    bill.surcharge = bill.water * tariff.surcharge_pct / 100
    bill.additional = tariff.additional
    return bill

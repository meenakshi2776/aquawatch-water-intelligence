import pytest

from src.billing import Slab, Tariff, TariffError, estimate_bill

SLABS = (Slab(10, 5), Slab(20, 10), Slab(None, 20))


def test_flat_rate_with_charges():
    bill = estimate_bill(12, Tariff.flat(10, fixed_per_month=50, additional=7, surcharge_pct=25))
    assert (bill.water, bill.fixed, bill.surcharge, bill.additional) == (120, 50, 30, 7)
    assert bill.total == 207


@pytest.mark.parametrize("kl, water", [(0, 0), (10, 50), (15, 100), (20, 150), (25, 250)])
def test_each_part_charged_at_its_slab(kl, water):
    bill = estimate_bill(kl, Tariff(SLABS))
    assert bill.water == pytest.approx(water)
    assert sum(line["kl"] for line in bill.lines) == pytest.approx(kl)


@pytest.mark.parametrize("kl, water", [(10, 50), (15, 150), (25, 500)])
def test_whole_volume_at_slab_reached(kl, water):
    assert estimate_bill(kl, Tariff(SLABS, whole_volume_at_top_rate=True)).water == pytest.approx(water)


def test_billing_period_scales_slabs_and_fixed_charge():
    two_months = estimate_bill(20, Tariff(SLABS, fixed_per_month=30), days=61)
    assert two_months.water == pytest.approx(100) and two_months.fixed == pytest.approx(60)
    assert estimate_bill(10, Tariff(SLABS), days=28).water == estimate_bill(10, Tariff(SLABS), days=31).water


@pytest.mark.parametrize("slabs", [(), (Slab(10, 5),), (Slab(None, 5), Slab(None, 6)), (Slab(20, 5), Slab(10, 6), Slab(None, 7)),
                                   (Slab(None, -1),), (Slab(0, 1), Slab(None, 2))])
def test_inconsistent_tariffs_rejected(slabs):
    with pytest.raises(TariffError):
        Tariff(tuple(slabs))


def test_bad_inputs_rejected():
    for args in ((-1, Tariff.flat(1)), (1, Tariff.flat(1), 0)):
        with pytest.raises(TariffError):
            estimate_bill(*args)

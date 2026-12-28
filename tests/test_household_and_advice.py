from dataclasses import replace

import pytest

from src.anomaly_detection import detect_anomalies
from src.conservation_advisor import AREAS, advise
from src.data_loader import load_sample
from src.data_validation import empty_records
from src.household_estimator import Household, UseRates, estimate_household


def test_household_estimate_by_hand():
    home = Household(occupants=2, bathrooms=1, baths_per_person_day=1, flushes_per_person_day=5, bathroom_cleans_per_week=7,
                     washing_loads_per_week=7, litres_per_load=60, dish_sessions_per_day=1, floor_cleaning_l_per_day=0)
    est = estimate_household(home)
    assert est.by_activity["Bathing"] == 40 and est.by_activity["Toilet"] == 60 and est.by_activity["Laundry"] == 60
    assert est.daily == pytest.approx(40 + 60 + 24 + 12 + 25 + 60 + 15)
    assert est.monthly == pytest.approx(30 * est.daily) and est.per_person == pytest.approx(est.daily / 2)


def test_showers_and_garden_add_water():
    base = Household()
    assert estimate_household(replace(base, shower_share=1.0)).daily > estimate_household(base).daily
    assert estimate_household(replace(base, garden_minutes_per_week=70)).by_activity["Garden"] == 120


@pytest.mark.parametrize("bad", [{"occupants": 0}, {"other_l_per_day": -1}, {"shower_share": 1.5}])
def test_bad_household_rejected(bad):
    with pytest.raises(ValueError):
        estimate_household(replace(Household(), **bad))


def test_without_data_only_general_advice_for_every_area():
    tips = advise(empty_records(), detect_anomalies(empty_records()))
    assert not any(t.personal for t in tips) and {t.area for t in tips} == set(AREAS)


def test_advice_follows_the_data(make_records):
    r = make_records([900.0] * 40, occupants=4)
    tips = advise(r, detect_anomalies(r))
    assert any("225 L per person" in t.because for t in tips)
    frugal = make_records([200.0] * 40, occupants=4)
    assert not any(t.personal for t in advise(frugal, detect_anomalies(frugal)))


def test_garden_advice_only_when_there_is_a_garden():
    none = advise(empty_records(), detect_anomalies(empty_records()), Household(), estimate_household(Household()))
    assert not any(t.personal and t.area == "Garden" for t in none)
    home = Household(garden_minutes_per_week=70, shower_share=1, shower_minutes=10)
    tips = advise(empty_records(), detect_anomalies(empty_records()), home, estimate_household(home), UseRates(toilet_flush_l=10))
    saving = {t.title: t.saving_l_per_day for t in tips if t.personal}
    assert saving["Shorten showers to 5 minutes"] == pytest.approx(4 * 5 * 9)
    assert saving["Reduce the flush volume"] == pytest.approx(4 * 5 * 4)
    assert {t.area for t in tips} == set(AREAS)


def test_recent_warnings_lead_to_leak_advice_first():
    r = load_sample("synthetic")
    r = r[r["date"] <= "2026-09-25"]
    assert advise(r, detect_anomalies(r))[0].title == "Do the 30-minute meter test"

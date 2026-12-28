import streamlit as st

from src import visualizations as viz
from src.household_estimator import Household, UseRates, estimate_household
from src.utils import URBAN_NORM_LPCD, fmt_litres

from . import state


def render() -> None:
    state.page_header("Household needs", "Estimate how much water your home needs from everyday habits. No records required.")
    h: Household = st.session_state.household
    r: UseRates = st.session_state.rates
    left, right = st.columns([6, 5], gap="large")
    with left, st.form("household_form"):
        a, b = st.columns(2)
        occupants = a.number_input("Occupants", 1, 5000, h.occupants, key="hh_occupants")
        bathrooms = b.number_input("Bathrooms", 0, 1000, h.bathrooms, key="hh_bathrooms")
        st.subheader("Bathroom")
        a, b = st.columns(2)
        baths = a.number_input("Baths per person, per day", 0.0, 10.0, h.baths_per_person_day, 0.5, key="hh_baths")
        flushes = b.number_input("Toilet flushes per person, per day", 0.0, 30.0, h.flushes_per_person_day, 1.0, key="hh_flushes")
        share = a.slider("How many baths are showers?", 0, 100, round(h.shower_share * 100), 10, format="%d%%", key="hh_share",
                         help="The rest are counted as bucket baths.")
        minutes = b.number_input("Minutes per shower", 0.0, 60.0, h.shower_minutes, 1.0, key="hh_minutes")
        cleans = a.number_input("Bathroom cleanings per week, each", 0.0, 21.0, h.bathroom_cleans_per_week, 1.0, key="hh_cleans")
        st.subheader("Kitchen and laundry")
        a, b = st.columns(2)
        dishes = a.number_input("Dishwashing by hand, times a day", 0.0, 20.0, h.dish_sessions_per_day, 1.0, key="hh_dishes")
        dishwasher = b.number_input("Dishwasher runs per week", 0.0, 50.0, h.dishwasher_runs_per_week, 1.0, key="hh_dishwasher")
        loads = a.number_input("Washing machine loads per week", 0.0, 200.0, h.washing_loads_per_week, 1.0, key="hh_loads")
        per_load = b.number_input("Litres per load", 0.0, 300.0, h.litres_per_load, 5.0, key="hh_per_load",
                                  help="Front loaders often use about 50 L, top loaders 80 to 120 L. Check the manual.")
        st.subheader("Outdoors and other")
        a, b = st.columns(2)
        garden = a.number_input("Garden hose, minutes per week", 0.0, 5000.0, h.garden_minutes_per_week, 10.0, key="hh_garden")
        floors = b.number_input("Floor cleaning, litres a day", 0.0, 5000.0, h.floor_cleaning_l_per_day, 5.0, key="hh_floors")
        vehicles = a.number_input("Vehicle washes per week", 0.0, 100.0, h.vehicle_washes_per_week, 1.0, key="hh_vehicles")
        other = b.number_input("Anything else, litres a day", 0.0, 100000.0, h.other_l_per_day, 10.0, key="hh_other",
                               help="For example an air cooler, a water purifier's reject water, or animals.")
        with st.expander("Change the volumes behind the estimate"):
            a, b = st.columns(2)
            rates = UseRates(
                bucket_bath_l=a.number_input("Bucket bath (L)", 0.0, 200.0, r.bucket_bath_l, key="r_bucket"),
                shower_l_per_min=b.number_input("Shower (L per minute)", 0.0, 40.0, r.shower_l_per_min, key="r_shower"),
                toilet_flush_l=a.number_input("Toilet flush (L)", 0.0, 25.0, r.toilet_flush_l, key="r_flush"),
                hand_tap_l_per_person=b.number_input("Hand and face washing (L per person a day)", 0.0, 100.0, r.hand_tap_l_per_person, key="r_hand"),
                drinking_cooking_l_per_person=a.number_input("Drinking and cooking (L per person a day)", 0.0, 50.0, r.drinking_cooking_l_per_person, key="r_cook"),
                dish_hand_wash_l=b.number_input("Dishwashing by hand (L each time)", 0.0, 200.0, r.dish_hand_wash_l, key="r_dish"),
                dishwasher_l=a.number_input("Dishwasher (L per run)", 0.0, 100.0, r.dishwasher_l, key="r_dishwasher"),
                garden_l_per_min=b.number_input("Garden hose (L per minute)", 0.0, 100.0, r.garden_l_per_min, key="r_garden"),
                bathroom_clean_l=a.number_input("Cleaning one bathroom (L)", 0.0, 200.0, r.bathroom_clean_l, key="r_clean"),
            )
        if st.form_submit_button("Update the estimate", type="primary"):
            st.session_state.household = Household(
                occupants=occupants, bathrooms=bathrooms, baths_per_person_day=baths, shower_share=share / 100, shower_minutes=minutes,
                flushes_per_person_day=flushes, bathroom_cleans_per_week=cleans, washing_loads_per_week=loads, litres_per_load=per_load,
                dish_sessions_per_day=dishes, dishwasher_runs_per_week=dishwasher, garden_minutes_per_week=garden,
                floor_cleaning_l_per_day=floors, vehicle_washes_per_week=vehicles,
                litres_per_vehicle_wash=h.litres_per_vehicle_wash, other_l_per_day=other)
            st.session_state.rates = rates
            st.session_state.household_saved = True
            state.flash("Estimate updated. Your answers are also used on the Ways to save page.")
            st.rerun()

    with right:
        home = st.session_state.household
        est = estimate_household(home, st.session_state.rates)
        st.header("Your estimate" if st.session_state.household_saved else "Estimate for the starting values")
        rows = [("Each day", fmt_litres(est.daily), f"For {home.occupants} occupant{'s' if home.occupants > 1 else ''}"),
                ("Each month", fmt_litres(est.monthly), "30 days"),
                ("Per person, per day", fmt_litres(est.per_person), f"Indian cities plan for {URBAN_NORM_LPCD} L")]
        records = state.records()
        if len(records) >= 7 and st.session_state.household_saved:
            actual = records.tail(30)["litres"].mean()
            rows.append(("Your records say", fmt_litres(actual), f"Average of your last {min(30, len(records))} recorded days"))
        state.facts(rows)
        st.markdown("**Litres a day by activity**")
        state.plot(viz.horizontal_bars(est.by_activity), "activities")
        st.caption("An estimate from typical volumes, not a measurement. Real use depends on your fittings and habits.")

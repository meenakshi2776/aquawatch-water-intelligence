import pandas as pd
import streamlit as st

from src import visualizations as viz
from src.billing import estimate_bill
from src.conservation_advisor import advise
from src.consumption_tracker import daily_series, monthly_summary, overview
from src.forecasting import estimate_month
from src.household_estimator import estimate_household
from src.utils import LITRES_PER_KL, URBAN_NORM_LPCD, fmt_litres, fmt_money, fmt_pct

from . import state


def _welcome() -> None:
    left, right = st.columns([7, 5], gap="large", vertical_alignment="center")
    with left:
        st.title("Know where your water goes")
        st.markdown(
            "Enter your daily water use, or readings from your meter, and AquaWatch shows your pattern, points out "
            "unusually high days that could mean a leak, and estimates next week's use and your bill. "
            "No sensor or smart meter is needed."
        )
    with right:
        st.html(viz.meter_register(0))
    if message := st.session_state.pop("flash", None):
        st.success(message)
    st.subheader("Start with your own records or an example")
    state.start_options()
    st.caption("With 14 days of records you get warnings about unusual use. With 28 days, forecasts are tested for "
               "accuracy, and with 90 days trained models are compared too.")


def render() -> None:
    records = state.records()
    if records.empty:
        _welcome()
        return

    state.page_header("Overview", "Your water use at a glance.")
    info, alerts, result = overview(records), state.alerts(), state.forecast()
    month = estimate_month(records, result) if result else None

    left, right = st.columns([5, 6], gap="large")
    with left:
        st.subheader(f"Used in {info['month']:%B %Y}")
        st.html(viz.meter_register(info["month_litres"]))
        covered = f"{info['month_days']} of {info['month_length']} days recorded."
        if info["month_change"] is not None:
            direction = "more" if info["month_change"] >= 0 else "less"
            covered += (f" Average daily use is {abs(info['month_change']):.0f}% {direction} than in the month before.")
        st.markdown(covered)
    with right:
        rows = [
            ("Average day", fmt_litres(info["avg_daily"]), f"Over {info['days']:,} recorded days"),
            ("Per person, per day", fmt_litres(info["per_person"]),
             f"Indian cities plan for {URBAN_NORM_LPCD} L" if info["per_person"] else "Add the number of occupants to see this"),
            ("Total recorded", fmt_litres(info["total"]), f"{info['first']:%d %b %Y} to {info['last']:%d %b %Y}"),
        ]
        if month:
            rows.append((f"Estimated for {month['start']:%B %Y}", fmt_litres(month["total"]),
                         f"{month['remaining_days']} days still to come" if month["remaining_days"] else "Month complete"))
            tariff = state.tariff()
            if tariff:
                days = (month["end"] - month["start"]).days + 1
                bill = estimate_bill(month["total"] / LITRES_PER_KL, tariff, days)
                rows.append(("Estimated monthly bill", fmt_money(bill.total), "From the tariff you entered"))
            else:
                rows.append(("Estimated monthly bill", "–", "Enter your tariff on the Bill estimate page"))
        state.facts(rows)

    recent = alerts[alerts["date"] > info["last"] - pd.Timedelta(days=30)] if len(alerts) else alerts
    if info["days"] < 14:
        st.info(f"Warnings about unusual use start after 14 days of records. You have {info['days']}.")
    elif len(recent):
        top = recent.iloc[0]
        st.warning(
            f"**{len(recent)} unusually high day{'s' if len(recent) > 1 else ''} in the last 30 days of records.** "
            f"Latest: {top['date']:%d %b %Y}, {fmt_litres(top['actual'])} against {fmt_litres(top['expected'])} expected. "
            "This may be extra use or possible leakage. It does not confirm a leak.")
        st.page_link(state.PAGES["unusual"], label="See the details and what to check")
    else:
        earlier = f" {len(alerts)} earlier day{'s were' if len(alerts) != 1 else ' was'} unusual." if len(alerts) else ""
        st.success(f"No unusually high days in the last 30 days of records.{earlier}")

    st.header("Daily use")
    daily = daily_series(records)
    span = st.segmented_control("Period", ["30 days", "90 days", "All"], default="90 days",
                                label_visibility="collapsed", key="trend_span") or "90 days"
    shown = daily if span == "All" else daily.iloc[-int(span.split()[0]):]
    state.plot(viz.daily_trend(shown, alerts), "trend")

    months = monthly_summary(records)
    left, right = st.columns(2, gap="large")
    with left:
        st.header("Month by month")
        state.plot(viz.period_bars(months, "month"), "months")
    with right:
        st.header("Next seven days")
        if result:
            state.plot(viz.forecast_chart(daily.iloc[-21:], result.days), "next_week")
            st.caption(f"About {fmt_litres(result.total)} in total. Method: {result.method.lower()}.")
        else:
            st.info("A forecast needs at least 7 days of records.")

    st.header("Where you could save")
    home = st.session_state.household if st.session_state.household_saved else None
    tips = advise(records, alerts, home, estimate_household(home, st.session_state.rates) if home else None,
                  st.session_state.rates)
    for tip in tips[:3]:
        st.markdown(f"**{tip.title}.** {tip.because or tip.detail}")
    st.page_link(state.PAGES["advice"], label="See all advice")

    with st.expander("See the monthly figures as a table"):
        table = months.assign(start=months["start"].dt.strftime("%b %Y"), change=months["change_pct"].map(fmt_pct))
        st.dataframe(table[["start", "litres", "days_recorded", "avg_daily", "per_person", "change"]], hide_index=True,
                     column_config=MONTH_COLUMNS)


MONTH_COLUMNS = {
    "start": "Month", "litres": st.column_config.NumberColumn("Litres", format="%,.0f"),
    "days_recorded": "Days recorded", "avg_daily": st.column_config.NumberColumn("Litres a day", format="%,.0f"),
    "per_person": st.column_config.NumberColumn("Per person a day", format="%,.0f"), "change": "Change in daily average",
}

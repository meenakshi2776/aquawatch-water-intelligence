import streamlit as st

from src import visualizations as viz
from src.consumption_tracker import daily_series
from src.forecasting import MIN_FOR_BASELINE, estimate_month
from src.utils import fmt_litres

from . import state


def render() -> None:
    state.page_header("Forecast", "What the next seven days and this month are likely to look like if your habits stay the same.")
    if not state.need_records(MIN_FOR_BASELINE, "make a forecast"):
        return
    records, result = state.records(), state.forecast()
    month = estimate_month(records, result)
    evaluation = result.evaluation

    state.plot(viz.forecast_chart(daily_series(records).iloc[-28:], result.days), "forecast")
    if evaluation:
        st.caption("The shaded range is as wide as the error that 8 in 10 past forecasts stayed within.")
    left, right = st.columns(2, gap="large")
    with left:
        st.header("Next seven days")
        state.facts([(f"{d.date:%A %d %b}", fmt_litres(d.litres), f"Likely between {fmt_litres(d.low)} and {fmt_litres(d.high)}")
                     for d in result.days.itertuples()] + [("Seven-day total", fmt_litres(result.total), "Sum of the days above")])
    with right:
        st.header(f"Estimate for {month['start']:%B %Y}")
        rows = [("Recorded so far", fmt_litres(month["recorded"]), f"{month['recorded_days']} days")]
        if month["missing_days"]:
            rows.append(("Days you did not record", fmt_litres(month["filled"]), f"{month['missing_days']} days at your average for the month"))
        rows += [("Still to come", fmt_litres(month["future"]), f"{month['remaining_days']} days, from the forecast"),
                 ("Estimated month", fmt_litres(month["total"]), "An estimate, not a meter reading")]
        state.facts(rows)

    st.header("How accurate is it?")
    st.markdown(result.note)
    if evaluation is None:
        return
    chosen = evaluation.table[evaluation.table["Chosen"]].iloc[0]
    st.markdown(f"On the test days, {evaluation.test_start:%d %b %Y} to {evaluation.test_end:%d %b %Y}, forecasts were off by "
                f"**{chosen['MAE']:,.0f} L a day** on average, or {chosen['WAPE']:.0f}% of the water used.")
    if chosen["WAPE"] > 35:
        st.warning("Your use changes a lot from day to day, so treat single-day forecasts as rough. Totals over a week or month are steadier.")
    state.plot(viz.actual_vs_predicted(evaluation.comparison), "comparison")
    st.caption("Each prediction was made up to seven days ahead, using only earlier records.")
    st.subheader("Methods compared on the test days")
    table = evaluation.table.sort_values("MAE").assign(Chosen=lambda t: t["Chosen"].map({True: "Used", False: ""}))
    number = lambda label, help_: st.column_config.NumberColumn(label, format="%.1f", help=help_)  # noqa: E731
    st.dataframe(table, hide_index=True, column_config={
        "Validation MAE": number("Selection error (L)", "Average error on the earlier period used to choose the method"),
        "MAE": number("MAE (L)", "Average size of the error"),
        "RMSE": number("RMSE (L)", "Like MAE, but large misses count more"),
        "WAPE": number("WAPE (%)", "Total error as a share of total use"),
        "MAPE": number("MAPE (%)", "Average percentage error. Blank when some days are near zero, which makes it misleading")})
    st.caption("The method is picked on an earlier period, so the one used is not always the best on the test days. "
               "Picking it on the test days would make the accuracy look better than it is.")

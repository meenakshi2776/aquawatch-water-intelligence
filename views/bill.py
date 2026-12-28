import pandas as pd
import streamlit as st

from src.billing import Slab, Tariff, TariffError, estimate_bill
from src.consumption_tracker import monthly_summary
from src.forecasting import estimate_month
from src.utils import LITRES_PER_KL, fmt_litres, fmt_money

from . import state

FLAT, SLABS = "One price for all use", "Slabs (price changes with use)"


def _tariff_form() -> None:
    saved = state.tariff()
    ways = [FLAT, SLABS]
    way = st.radio("How does your water board charge?", ways, 1 if saved and len(saved.slabs) > 1 else 0, horizontal=True, key="tariff_way")
    with st.form("tariff_form"):
        if way == FLAT:
            rate = st.number_input("Price per kilolitre (₹)", 0.0, None,
                                   saved.slabs[0].rate if saved and len(saved.slabs) == 1 else None, key="flat_rate",
                                   help="1 kilolitre is 1,000 litres. The price is printed on your bill.")
            whole = False
        else:
            st.markdown("One row per slab, lowest first. Limits are kilolitres **per month**. Leave the last limit empty.")
            rows = ([{"Up to (kL a month)": s.upto_kl, "Price per kL (₹)": s.rate} for s in saved.slabs]
                    if saved and len(saved.slabs) > 1 else [{"Up to (kL a month)": None, "Price per kL (₹)": None}] * 3)
            table = st.data_editor(pd.DataFrame(rows, dtype=float), num_rows="dynamic", hide_index=True, width="stretch", key="slab_table")
            whole = st.checkbox("The slab I reach sets the price for all my water", saved.whole_volume_at_top_rate if saved else False,
                                key="whole", help="Leave this off if each part of your use is charged at its own slab, which is more common.")
        a, b, c = st.columns(3)
        fixed = a.number_input("Fixed charge per month (₹)", 0.0, None, saved.fixed_per_month if saved else 0.0, key="fixed")
        surcharge = b.number_input("Sewerage or surcharge (% of water)", 0.0, 500.0, saved.surcharge_pct if saved else 0.0, key="surcharge")
        extra = c.number_input("Other charges per bill (₹)", 0.0, None, saved.additional if saved else 0.0, key="extra")
        if not st.form_submit_button("Save tariff", type="primary"):
            return
    charges = dict(fixed_per_month=fixed, additional=extra, surcharge_pct=surcharge)
    try:
        if way == FLAT:
            if rate is None:
                raise TariffError("Enter the price per kilolitre from your water bill.")
            st.session_state.tariff = Tariff.flat(rate, **charges)
        else:
            filled = table.dropna(how="all")
            if filled["Price per kL (₹)"].isna().any():
                raise TariffError("Every slab needs a price.")
            slabs = tuple(Slab(None if pd.isna(limit) else float(limit), float(price)) for limit, price in filled.itertuples(index=False))
            st.session_state.tariff = Tariff(slabs, whole_volume_at_top_rate=whole, **charges)
    except TariffError as problem:
        st.error(str(problem))
        return
    state.flash("Tariff saved for this session.")
    st.rerun()


def _consumption() -> tuple[float, int]:
    records = state.records()
    options: dict[str, tuple[float, int]] = {}
    if len(records):
        if len(records) >= 7:
            month = estimate_month(records, state.forecast())
            days = (month["end"] - month["start"]).days + 1
            options[f"Estimated {month['start']:%B %Y}: {fmt_litres(month['total'])}"] = (month["total"], days)
        full = monthly_summary(records)
        full = full[full["days_recorded"] == full["days_in_period"]].iloc[::-1].head(6)
        for row in full.itertuples():
            options[f"Recorded {row.start:%B %Y}: {fmt_litres(row.litres)}"] = (row.litres, int(row.days_in_period))
    own = "Enter an amount"
    choice = st.selectbox("Water to bill", [*options, own], key="bill_source")
    if choice != own:
        return options[choice][0] / LITRES_PER_KL, options[choice][1]
    a, b = st.columns(2)
    return (a.number_input("Water used (kilolitres)", 0.0, None, 15.0, key="bill_kl"),
            int(b.number_input("Billing period (days)", 1, 366, 30, key="bill_days")))


def render() -> None:
    state.page_header("Bill estimate", "Enter the rates from your own water bill to estimate what your use will cost.")
    left, right = st.columns([6, 5], gap="large")
    with left:
        st.header("Your tariff")
        st.markdown("Rates differ between cities and change over time, so none are filled in for you.")
        _tariff_form()
    with right:
        st.header("Estimated bill")
        kl, days = _consumption()
        tariff = state.tariff()
        if tariff is None:
            st.info("Save your tariff to see the estimate.")
            return
        bill = estimate_bill(kl, tariff, days)
        rows = [(f"Water, {line['slab'].lower()}", fmt_money(line["amount"]), f"{line['kl']:,.2f} kL at {fmt_money(line['rate'])}")
                for line in bill.lines]
        for label, amount, note in (("Fixed charge", bill.fixed, f"For {days} days"),
                                    ("Sewerage or surcharge", bill.surcharge, f"{tariff.surcharge_pct:g}% of the water charge"),
                                    ("Other charges", bill.additional, "Per bill")):
            if amount:
                rows.append((label, fmt_money(amount), note))
        rows.append(("Estimated total", fmt_money(bill.total), f"{kl:,.2f} kL over {days} days"))
        state.facts(rows)
        st.caption("This is an estimate from the rates you entered, not a bill. Your provider may add taxes, arrears, minimum "
                   "charges or rounding. Slab limits are scaled when the period is not one month.")

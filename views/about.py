import json

import pandas as pd
import streamlit as st

from src.data_loader import ROOT
from src.utils import AUTHOR, FULL_NAME, REPO_URL, TAGLINE

from . import state


def render() -> None:
    state.page_header("About and method", f"**{FULL_NAME}**  \n{TAGLINE}")
    st.markdown(f"Created by **{AUTHOR}**. The source code, tests and documentation are on [GitHub]({REPO_URL}).")

    st.header("What a warning means")
    st.markdown(
        "Each day is compared with your own previous normal days, never with other homes. A day is flagged when at least two checks agree "
        "(rolling average and deviation, interquartile range, and Isolation Forest once you have 60 days), or when a whole week stays clearly "
        "above the weeks before it. Your weekly routine is allowed for. Days you mark as not a leak count as normal from then on.\n\n"
        "The app sees totals, not pipes. It cannot tell a leak from a house full of guests, so a warning is only a reason to check.")

    results = json.loads((ROOT / "data" / "evaluation" / "results.json").read_text())
    real = json.loads((ROOT / "data" / "evaluation" / "real_homes.json").read_text())
    st.header("How well it works on real homes")
    leaks, daily = real["labelled_leaks"], real["daily"]
    st.markdown("**Hourly check.** Researchers at the University of Ferrara marked which days had a leak in the meter data of 211 homes. "
                "They judged this from the flow pattern, so it is expert opinion and not proof from a plumber. "
                "This is how often the app raised a sign of a leak, on days not used while building it:")
    st.dataframe(pd.DataFrame(leaks["by_size"]), hide_index=True, column_config={
        "size": "Leak marked by the expert", "days": st.column_config.NumberColumn("Days", format="%,d"),
        "never_stopped_pct": st.column_config.NumberColumn("Water never stopped", format="%.1f%%"),
        "with_drip_check_pct": st.column_config.NumberColumn("Including the drip check", format="%.1f%%")})
    st.markdown(f"**Daily check.** On {daily['homes']} homes in the DAIAD project, leaks were added to real daily totals. "
                "The last column shows how often the same days were flagged with nothing added, so the difference is what the check really finds.")
    for name, row in daily["warnings"].items():
        if name == st.session_state.sensitivity:
            st.dataframe(pd.DataFrame({"Leak added": list(row["found_pct"]), "Found": list(row["found_pct"].values()),
                                       "Flagged anyway": list(row["warned_anyway_pct"].values())}), hide_index=True,
                         column_config={c: st.column_config.NumberColumn(c, format="%d%%") for c in ("Found", "Flagged anyway")})
            st.markdown(f"With the sensitivity you have chosen ({name.lower()}), real homes got {row['warnings_per_100_days']:.1f} warnings per 100 days.")
    st.markdown("Small leaks are hard to see in daily totals, so use the overnight meter test for those.")
    fc = daily["forecast"]
    st.markdown(f"**Forecasts.** On the same homes the app's daily forecasts were off by {fc['mean_wape']['Chosen by the app']:.0f}% on average, "
                f"against {fc['mean_wape']['Moving average (28 days)']:.0f}% for a plain 28-day average. Totals for a whole week were off by "
                f"{fc['weekly_total_error_pct']:.0f}%.")

    st.header("How well the leak check works on synthetic homes")
    d = results["detection"]
    st.markdown(f"Leaks were added to {d['homes']} **synthetic** homes, so the right answers are known.")
    st.dataframe(pd.DataFrame(d["by_leak"]), hide_index=True, column_config={
        "leak": "Leak added", "days": "Lasts (days)", "found_pct": st.column_config.NumberColumn("Found", format="%.0f%%"),
        "leak_days_flagged_pct": st.column_config.NumberColumn("Leak days flagged", format="%.0f%%"),
        "median_delay": st.column_config.NumberColumn("Days until first warning", format="%.0f")})
    st.markdown(f"On {d['clean_homes']} synthetic homes with no leak, it gave {d['false_per_100']:.1f} false warnings per 100 days. "
                "Real homes are less regular than simulated ones, so expect more in practice.")

    st.header("Forecasts on the example data")
    st.markdown("Average error on days the models had not seen, forecasting up to seven days ahead. The real flat has one occupant whose "
                "daily use varies a lot, which is why the error is large. There, a plain seven-day average did better than the method the app picked.")
    st.dataframe(pd.DataFrame(results["forecast_summary"]), hide_index=True, column_config={
        "dataset": "Dataset", "method": "Method used", "test_days": "Test days",
        "MAE": st.column_config.NumberColumn("MAE (L)", format="%.1f"), "RMSE": st.column_config.NumberColumn("RMSE (L)", format="%.1f"),
        "WAPE": st.column_config.NumberColumn("WAPE", format="%.1f%%"),
        "best_simple": st.column_config.NumberColumn("Best simple average, MAE (L)", format="%.1f")})

    st.header("Data")
    st.markdown(
        "- **Real:** daily totals derived from [WEUSEDTO](https://github.com/AnnaDiMauro/WEUSEDTO-Data) by A. Di Mauro, S. Venticinque, "
        "G. F. Santonastaso and A. Di Nardo, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Summed to days and hours; "
        "five fixtures included.\n"
        "- **Real, used only for testing:** [Intra-Domestic Water Leaks](https://github.com/rzese/Intra-Domestic-Water-Leaks-Dataset) by R. Zese, "
        "E. Bellodi, C. Luciani and S. Alvisi, and [DAIAD trial data](https://github.com/DAIAD/data), both CC BY-SA 4.0. Not copied into this project.\n"
        "- **Synthetic:** a made-up family of four, generated by code in this project and labelled as synthetic wherever it appears.")
    st.header("Privacy")
    st.markdown("Your records are kept in your own browser on this device, so they are there when you come back. The server holds them only in "
                "memory while you use the site, and never writes them to disk or shares them. Turn off *Remember my records on this device* in the "
                "sidebar to erase the saved copy. Clearing your browser data also erases it, so download a copy now and then.")

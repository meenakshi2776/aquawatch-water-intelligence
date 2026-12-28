"""Plotly charts and the meter register. Each function takes data and returns a figure or HTML."""

from __future__ import annotations

import html

import pandas as pd
import plotly.graph_objects as go

from .utils import LITRES_PER_KL, URBAN_NORM_LPCD

INK, MUTED, GRID = "#16323d", "#5a7079", "#dfe7ea"
WATER, BRASS, SIGNAL = "#1b6ca8", "#b3761a", "#c23b22"
WATER_LIGHT, BRASS_BAND = "#a9c8de", "rgba(179,118,26,0.16)"
FONT = "Sofia Sans, sans-serif"


def _style(fig: go.Figure, height: int = 320, legend: bool = False, unit: str = "Litres") -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=62, r=12, t=40 if legend else 14, b=44),
        paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", font=dict(family=FONT, size=14, color=INK),
        showlegend=legend, legend=dict(orientation="h", y=1.0, yanchor="bottom", x=0, title=None),
        hoverlabel=dict(bgcolor="#ffffff", bordercolor=GRID, font=dict(family=FONT, color=INK, size=14)),
        bargap=0.28, dragmode=False,
    )
    fig.update_xaxes(showgrid=False, linecolor="#9fb1b8", tickfont_color=MUTED, fixedrange=True, automargin=True)
    fig.update_yaxes(automargin=True, gridcolor=GRID, zeroline=False, tickfont_color=MUTED, rangemode="tozero", fixedrange=True,
                     separatethousands=True, title=dict(text=unit, font=dict(size=13, color=MUTED)))
    return fig


def meter_register(litres: float) -> str:
    """The number wheel of a water meter: black digits are kilolitres, red digits are litres."""
    total = max(0, int(round(litres)))
    text = f"{total:06d}"
    kl, rest = text[:-3], text[-3:]
    wheels = "".join(f'<span class="aw-w">{d}</span>' for d in kl)
    wheels += "".join(f'<span class="aw-w aw-l">{d}</span>' for d in rest)
    label = f"{total / LITRES_PER_KL:,.3f} kilolitres"
    return (f'<div class="aw-reg" role="img" aria-label="{label}"><div class="aw-ws">{wheels}</div>'
            '<div class="aw-key"><span>kilolitres in black</span><span class="aw-kl">litres in red</span></div></div>')


REGISTER_CSS = f"""
.aw-reg{{display:inline-block;max-width:100%}}
.aw-ws{{display:inline-flex;gap:3px;padding:7px;background:#22343b;border:3px solid {BRASS};border-radius:6px}}
.aw-w{{font-family:'Sofia Sans Condensed',sans-serif;font-weight:700;font-size:clamp(2.1rem,7vw,3.5rem);line-height:1;
padding:.12em .2em .08em;min-width:.86em;text-align:center;background:#fdfdfb;color:#14242a;border-radius:2px;
font-variant-numeric:tabular-nums}}
.aw-l{{background:{SIGNAL};color:#fff}}
.aw-key{{display:flex;justify-content:space-between;font-size:.86rem;color:{MUTED};margin-top:5px;gap:1rem}}
.aw-kl{{color:{SIGNAL}}}
"""


def daily_trend(daily: pd.Series, alerts: pd.DataFrame | None = None) -> go.Figure:
    average = daily.rolling(7, min_periods=4).mean()
    fig = go.Figure()
    fig.add_bar(x=daily.index, y=daily, name="Each day", marker_color=WATER_LIGHT,
                hovertemplate="%{x|%a %d %b %Y}<br>%{y:,.0f} L<extra></extra>")
    fig.add_scatter(x=average.index, y=average, name="Seven-day average", mode="lines",
                    line=dict(color=WATER, width=2.5), hoverinfo="skip")
    if alerts is not None and len(alerts):
        shown = alerts[alerts["date"].isin(daily.index)]
        if len(shown):
            fig.add_scatter(x=shown["date"], y=shown["actual"], name="Unusually high", mode="markers",
                            marker=dict(color=SIGNAL, size=10, symbol="diamond", line=dict(color="#fff", width=2)),
                            customdata=shown[["expected"]],
                            hovertemplate="%{x|%a %d %b %Y}<br>%{y:,.0f} L, expected %{customdata[0]:,.0f} L<extra></extra>")
    return _style(fig, 340, legend=True)


def period_bars(table: pd.DataFrame, kind: str) -> go.Figure:
    """Weekly or monthly totals. Periods with missing days are drawn lighter."""
    partial = table["days_recorded"] < table["days_in_period"]
    label = table["start"].dt.strftime("%b %Y") if kind == "month" else table["start"].dt.strftime("%d %b %Y")
    fig = go.Figure()
    for mask, name, colour in ((~partial, "All days recorded", WATER), (partial, "Some days missing", WATER_LIGHT)):
        part = table[mask]
        if len(part):
            fig.add_bar(x=part["start"], y=part["litres"] / LITRES_PER_KL, name=name, marker_color=colour,
                        customdata=list(zip(label[mask], part["days_recorded"], part["days_in_period"], part["avg_daily"])),
                        hovertemplate="%{customdata[0]}<br>%{y:,.2f} kL<br>%{customdata[1]} of %{customdata[2]} days"
                                      "<br>%{customdata[3]:,.0f} L a day<extra></extra>")
    _style(fig, 300, legend=partial.any() and not partial.all(), unit="Kilolitres")
    if kind == "month":
        fig.update_xaxes(tickformat="%b\n%Y", dtick="M1" if len(table) <= 14 else "M3")
    return fig


def unusual_chart(analysis: pd.DataFrame) -> go.Figure:
    data = analysis.set_index("date").reindex(pd.date_range(analysis["date"].min(), analysis["date"].max()))
    fig = go.Figure()
    fig.add_scatter(x=data.index, y=data["litres"], name="Actual", mode="lines", line=dict(color=WATER, width=2),
                    hovertemplate="%{x|%a %d %b %Y}<br>Actual %{y:,.0f} L<extra></extra>")
    fig.add_scatter(x=data.index, y=data["expected"], name="Expected", mode="lines",
                    line=dict(color=MUTED, width=2, dash="dash"), hovertemplate="Expected %{y:,.0f} L<extra></extra>")
    high = data[data["flagged"].eq(True)]
    if len(high):
        fig.add_scatter(x=high.index, y=high["litres"], name="Unusually high", mode="markers",
                        marker=dict(color=SIGNAL, size=11, symbol="diamond", line=dict(color="#fff", width=2)), hoverinfo="skip")
    _style(fig, 360, legend=True)
    return fig.update_layout(hovermode="x unified")


def hourly_chart(hourly: pd.Series, runs: list) -> go.Figure:
    fig = go.Figure(go.Scatter(x=hourly.index, y=hourly, mode="lines", line=dict(color=WATER, width=1.5),
                               hovertemplate="%{x|%d %b, %H:%M}<br>%{y:,.1f} L<extra></extra>"))
    for run in runs:
        fig.add_vrect(x0=run.start, x1=run.end, fillcolor=SIGNAL, opacity=0.12, line_width=0,
                      annotation_text="Never stopped", annotation_position="top left",
                      annotation_font=dict(color=SIGNAL, size=13))
    return _style(fig, 300, unit="Litres per hour")


def forecast_chart(recent: pd.Series, days: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_scatter(x=recent.index, y=recent, name="Recorded", mode="lines", line=dict(color=WATER, width=2.5),
                    hovertemplate="%{x|%a %d %b}<br>Recorded %{y:,.0f} L<extra></extra>")
    fig.add_scatter(x=pd.concat([days["date"], days["date"][::-1]]), y=pd.concat([days["high"], days["low"][::-1]]),
                    mode="lines", fill="toself", fillcolor=BRASS_BAND, line=dict(width=0), name="Likely range", hoverinfo="skip")
    fig.add_scatter(x=days["date"], y=days["litres"], name="Forecast", mode="lines+markers",
                    line=dict(color=BRASS, width=2.5, dash="dot"), marker=dict(size=8),
                    customdata=days[["low", "high"]],
                    hovertemplate="%{x|%a %d %b}<br>Forecast %{y:,.0f} L<br>"
                                  "Range %{customdata[0]:,.0f} to %{customdata[1]:,.0f} L<extra></extra>")
    return _style(fig, 340, legend=True)


def actual_vs_predicted(comparison: pd.DataFrame) -> go.Figure:
    full = comparison.set_index("date").reindex(pd.date_range(comparison["date"].min(), comparison["date"].max()))
    fig = go.Figure()
    fig.add_scatter(x=full.index, y=full["actual"], name="Actual", mode="lines", line=dict(color=WATER, width=2),
                    hovertemplate="Actual %{y:,.0f} L<extra></extra>")
    fig.add_scatter(x=full.index, y=full["predicted"], name="Predicted", mode="lines",
                    line=dict(color=BRASS, width=2, dash="dot"), hovertemplate="Predicted %{y:,.0f} L<extra></extra>")
    _style(fig, 320, legend=True)
    return fig.update_layout(hovermode="x unified")


def horizontal_bars(values: dict[str, float], unit: str = "L", height_per_bar: int = 38) -> go.Figure:
    items = sorted(((k, v) for k, v in values.items() if v > 0), key=lambda kv: kv[1])
    fig = go.Figure(go.Bar(
        x=[v for _, v in items], y=[k for k, _ in items], orientation="h", marker_color=WATER,
        text=[f"{v:,.0f} {unit}" for _, v in items], textposition="outside", cliponaxis=False,
        textfont=dict(color=INK), hovertemplate="%{y}: %{x:,.0f} " + html.escape(unit) + "<extra></extra>"))
    _style(fig, 40 + height_per_bar * max(1, len(items)), unit="")
    fig.update_layout(margin=dict(l=8, r=8, t=8, b=8))
    fig.update_xaxes(visible=False, range=[0, max((v for _, v in items), default=1) * 1.18])
    return fig.update_yaxes(showgrid=False, tickfont_color=INK)


def per_person_bars(table: pd.DataFrame) -> go.Figure:
    part = table.dropna(subset=["per_person"])
    fig = go.Figure(go.Bar(x=part["start"], y=part["per_person"], marker_color=WATER,
                           hovertemplate="%{x|%b %Y}<br>%{y:,.0f} L per person per day<extra></extra>"))
    fig.add_hline(y=URBAN_NORM_LPCD, line=dict(color=MUTED, dash="dash", width=1.5),
                  annotation_text=f"Urban planning norm, {URBAN_NORM_LPCD} L", annotation_position="top left",
                  annotation_font=dict(color=MUTED, size=13))
    _style(fig, 300, unit="Litres per person per day")
    fig.update_yaxes(range=[0, max(URBAN_NORM_LPCD, part["per_person"].max()) * 1.2])
    return fig.update_xaxes(tickformat="%b\n%Y", dtick="M1" if len(part) <= 14 else "M3")

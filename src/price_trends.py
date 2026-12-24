from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go


INTERVALS = ("0–6h", "6–12h", "12–24h", "24–48h", "48–72h", "72–120h", "120h+")
INTERVAL_INDEX = pd.CategoricalIndex(INTERVALS, ordered=True, categories=INTERVALS, name="lead_time_interval")
GROUP_FIELDS = ["route", "cabin_normalized", "Agancy"]
MILLION_TOMAN = 10_000_000


def eligible_offerings(prepared: pd.DataFrame) -> pd.DataFrame:
    lead = prepared["lead_time_hours"]
    eligible = prepared.loc[prepared["has_valid_price"] & np.isfinite(lead) & lead.gt(0)].copy()
    eligible["price"] = pd.to_numeric(eligible["price"])
    eligible["lead_time_interval"] = pd.cut(
        eligible["lead_time_hours"], [0, 6, 12, 24, 48, 72, 120, np.inf],
        right=False, labels=INTERVALS, ordered=True,
    )
    return eligible


def select_routes(eligible: pd.DataFrame) -> pd.Series:
    counts = eligible["route"].value_counts().sort_index()
    return counts.sort_values(ascending=False, kind="stable").head(3).rename("observation_count")


def price_summary(eligible: pd.DataFrame, routes: pd.Index | None = None) -> pd.DataFrame:
    groups = ["lead_time_interval"]
    index = INTERVAL_INDEX
    if routes is not None:
        eligible = eligible.loc[eligible["route"].isin(routes)]
        groups.insert(0, "route")
        index = pd.MultiIndex.from_product([routes, INTERVAL_INDEX], names=groups)

    prices = eligible.groupby(groups, observed=True)["price"]
    summary = pd.DataFrame({
        "observation_count": prices.size(),
        "median_price": prices.median(),
        "q1_price": prices.quantile(.25, interpolation="linear"),
        "q3_price": prices.quantile(.75, interpolation="linear"),
    }).reindex(index)
    summary["observation_count"] = summary["observation_count"].fillna(0).astype(int)
    summary["iqr_price"] = summary["q3_price"] - summary["q1_price"]
    return summary


def composition_summary(eligible: pd.DataFrame) -> pd.DataFrame:
    labels = eligible.melt(
        id_vars="lead_time_interval", value_vars=GROUP_FIELDS, var_name="dimension", value_name="value",
    )
    counts = (
        labels.groupby(["lead_time_interval", "dimension", "value"], observed=True, dropna=False)
        .size().reset_index(name="observation_count")
    )
    counts["eligible_count"] = counts.groupby(["lead_time_interval", "dimension"], observed=True)[
        "observation_count"
    ].transform("sum")
    counts["percentage"] = 100 * counts["observation_count"] / counts["eligible_count"]
    return counts


def normalized_price_summary(eligible: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    labels = eligible[GROUP_FIELDS].astype("string").apply(lambda column: column.str.strip())
    usable = labels.ne("").fillna(False).all(axis=1)
    groups = eligible.loc[usable].groupby(GROUP_FIELDS, observed=True).agg(
        observations=("price", "size"),
        intervals=("lead_time_interval", "nunique"),
        group_median_price=("price", "median"),
    )
    medians = groups.loc[groups["observations"].ge(20) & groups["intervals"].ge(2), "group_median_price"]
    subset = eligible.join(medians, on=GROUP_FIELDS, how="inner")
    subset["normalized_price_index"] = subset["price"] / subset["group_median_price"]
    intervals = subset.groupby("lead_time_interval", observed=False)
    indices = intervals["normalized_price_index"]
    represented = subset.drop_duplicates(["lead_time_interval", *GROUP_FIELDS])
    summary = pd.DataFrame({
        "observation_count": intervals.size(),
        "represented_group_count": represented.groupby("lead_time_interval", observed=False).size(),
        "restricted_median_price": intervals["price"].median(),
        "median_index": indices.median(),
        "q1_index": indices.quantile(.25, interpolation="linear"),
        "q3_index": indices.quantile(.75, interpolation="linear"),
        "eligible_count": eligible.groupby("lead_time_interval", observed=False).size(),
    }).reindex(INTERVAL_INDEX)
    summary["coverage_pct"] = 100 * summary["observation_count"] / summary["eligible_count"].replace(0, np.nan)
    return summary, len(medians)


def _price_trace(stats: pd.DataFrame, name: str, color: str) -> go.Scatter:
    stats = stats.reindex(INTERVALS[::-1])
    quartiles = stats[["q1_price", "q3_price"]] / MILLION_TOMAN
    hover = quartiles.assign(observation_count=stats["observation_count"])
    return go.Scatter(
        x=stats.index.tolist(), y=(stats["median_price"] / MILLION_TOMAN).tolist(),
        name=name, mode="lines+markers", connectgaps=False, line={"color": color, "width": 3},
        marker={"size": 8}, customdata=hover.to_numpy().tolist(),
        hovertemplate=("%{fullData.name} · %{x}<br>Observations: %{customdata[2]:,.0f}"
                       "<br>Median: %{y:,.2f}<br>Q1: %{customdata[0]:,.2f}"
                       "<br>Q3: %{customdata[1]:,.2f}<extra></extra>"),
    )


def write_trend_charts(
    market: pd.DataFrame, routes: pd.DataFrame, normalized: pd.DataFrame, output_dir: Path,
) -> None:
    category_order = list(reversed(INTERVALS))
    market_fig = go.Figure()
    for column, fill in (("q1_price", None), ("q3_price", "tonexty")):
        market_fig.add_scatter(
            x=category_order, y=(market[column].reindex(category_order) / MILLION_TOMAN).tolist(),
            mode="lines", line={"width": 0}, fill=fill, fillcolor="rgba(29, 100, 133, 0.16)",
            hoverinfo="skip", showlegend=False, connectgaps=False,
        )
    market_fig.add_trace(_price_trace(market, "Market", "#1d6485"))
    market_fig.update_layout(showlegend=False)

    route_fig = go.Figure()
    for (name, stats), color in zip(
        routes.groupby(level="route", sort=False), ("#1d6485", "#a4441e", "#63518f"),
    ):
        route_fig.add_trace(_price_trace(stats.droplevel("route"), name, color))
    route_fig.update_layout(legend={"orientation": "h", "y": -0.22})

    stats = normalized.reindex(category_order)
    index_fig = go.Figure(go.Scatter(
        x=category_order, y=stats["median_index"].tolist(), mode="lines+markers", connectgaps=False,
        name="Normalized median", line={"color": "#1d6485", "width": 3}, marker={"size": 8},
        customdata=stats[["observation_count", "represented_group_count", "q1_index", "q3_index"]].to_numpy().tolist(),
        hovertemplate=("%{x}<br>Observations: %{customdata[0]:,.0f}<br>Groups: %{customdata[1]:,.0f}"
                       "<br>Median index: %{y:.4f}<br>Q1: %{customdata[2]:.4f}"
                       "<br>Q3: %{customdata[3]:.4f}<extra></extra>"),
    ))
    index_fig.add_hline(y=1, line_dash="dot", line_color="#576577")

    price_axis = "Offered price (million toman, assuming IRR)"
    charts = (
        (market_fig, "market_price_trend", "Market offered prices by lead time",
         "Cross-sectional summary of observed offerings. Shading shows Q1–Q3 dispersion.", price_axis),
        (route_fig, "route_price_trends", "Offered prices on selected directed routes",
         "Cross-sectional medians for the three routes with the most eligible observations.", price_axis),
        (index_fig, "normalized_price_trend", "Normalized offered prices by lead time",
         "Restricted normalization sample. The reference line at 1 marks the group median.", "Median price index"),
    )
    for figure, filename, title, subtitle, y_label in charts:
        figure.update_layout(
            template="plotly_white", height=520,
            title={"text": title, "subtitle": {"text": subtitle}},
            font={"family": "Arial, sans-serif", "size": 14, "color": "#162438"},
            margin={"l": 75, "r": 36, "t": 90, "b": 100},
            xaxis={"type": "category", "categoryorder": "array", "categoryarray": category_order,
                   "title": "Lead time before departure (categorical intervals)"},
            yaxis={"title": y_label, "tickformat": ".3f" if filename.startswith("normalized") else ",.2f",
                   "automargin": True},
        )
        figure.write_html(output_dir / f"{filename}.html", full_html=True, include_plotlyjs=True,
                          config={"displaylogo": False})

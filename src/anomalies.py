from math import isfinite
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


CONTEXT = ["route", "cabin_normalized"]
OFFER_FIELDS = [
    "id", "flight_key", *CONTEXT, "Agancy", "Airline_Code", "flight_Num",
    "departure_at", "crawled_at", "lead_time_hours", "price",
]
GROUP_FIELDS = ["group_observation_count", "group_median_price", "log_q1", "log_q3", "log_iqr"]
HIGH = "high_price_anomaly"
LOW = "low_price_anomaly"
DIRECTIONS = {HIGH: ("High price", "#a4441e"), LOW: ("Low price", "#1d6485")}


def _log_fences(rows: pd.DataFrame, multiplier: float) -> tuple[pd.Series, pd.Series]:
    distance = multiplier * rows["log_iqr"]
    return rows["log_q1"] - distance, rows["log_q3"] + distance


def detect_price_anomalies(
    df: pd.DataFrame, min_group_size: int = 20, iqr_multiplier: float = 1.5,
) -> pd.DataFrame:
    if min_group_size < 1:
        raise ValueError("min_group_size must be positive")
    if not isfinite(iqr_multiplier) or iqr_multiplier < 0:
        raise ValueError("iqr_multiplier must be finite and nonnegative")

    lead = df["lead_time_hours"]
    labels = df[CONTEXT].astype("string").apply(lambda column: column.str.strip())
    usable_context = labels.ne("").fillna(False).all(axis=1)
    eligible = (df["has_valid_price"] & np.isfinite(lead) & lead.gt(0) & usable_context).fillna(False).to_numpy(bool)

    results = df[OFFER_FIELDS].reset_index(drop=True)
    offers = results.loc[eligible, [*CONTEXT, "price"]].copy()
    offers["price"] = pd.to_numeric(offers["price"])
    offers["log_price"] = np.log(offers["price"])
    grouped = offers.groupby(CONTEXT, observed=True)
    logs = grouped["log_price"]
    groups = pd.DataFrame({
        "group_observation_count": logs.size(),
        "group_median_price": grouped["price"].median(),
        "log_q1": logs.quantile(.25, interpolation="linear"),
        "log_q3": logs.quantile(.75, interpolation="linear"),
    })
    groups["log_iqr"] = groups["log_q3"] - groups["log_q1"]
    details = offers[[*CONTEXT, "log_price"]].join(groups, on=CONTEXT)
    results = results.join(details.drop(columns=CONTEXT))
    results["group_observation_count"] = results["group_observation_count"].astype("Int64")

    sufficient = results["group_observation_count"].ge(min_group_size).fillna(False)
    assessable = sufficient & results["log_iqr"].gt(0)
    lower, upper = _log_fences(results, iqr_multiplier)
    results["lower_log_fence"] = lower.where(assessable)
    results["upper_log_fence"] = upper.where(assessable)
    results["lower_price_fence"] = np.exp(results["lower_log_fence"])
    results["upper_price_fence"] = np.exp(results["upper_log_fence"])
    price = pd.to_numeric(results["price"].where(assessable))
    results["median_gap_pct"] = 100 * (price / results["group_median_price"] - 1)

    log_price = results["log_price"]
    distance = np.maximum(log_price - results["log_q3"], results["log_q1"] - log_price)
    results["anomaly_score"] = distance.clip(lower=0) / results["log_iqr"].where(assessable)
    results["anomaly_status"] = "ineligible"
    results.loc[eligible, "anomaly_status"] = "insufficient_group_size"
    results.loc[sufficient, "anomaly_status"] = "zero_iqr"
    results.loc[assessable, "anomaly_status"] = "within_fences"
    results.loc[log_price.lt(results["lower_log_fence"]), "anomaly_status"] = LOW
    results.loc[log_price.gt(results["upper_log_fence"]), "anomaly_status"] = HIGH
    results.index = df.index
    return results


def anomaly_group_summary(results: pd.DataFrame) -> pd.DataFrame:
    eligible = results.loc[results["anomaly_status"].ne("ineligible")]
    status = eligible["anomaly_status"]
    grouped = eligible.assign(
        high_anomaly_count=status.eq(HIGH), low_anomaly_count=status.eq(LOW),
        assessable_count=eligible["anomaly_score"].notna(),
    ).groupby(CONTEXT, observed=True)
    stats = grouped[[*GROUP_FIELDS, "lower_price_fence", "upper_price_fence", "anomaly_status"]].first()
    first_status = stats.pop("anomaly_status")
    stats["assessment_status"] = first_status.where(
        first_status.isin(["insufficient_group_size", "zero_iqr"]), "assessable",
    )
    counts = grouped[["high_anomaly_count", "low_anomaly_count", "assessable_count"]].sum()
    stats = stats.join(counts)
    stats["total_anomaly_count"] = stats["high_anomaly_count"] + stats["low_anomaly_count"]
    stats["flag_rate_pct"] = 100 * stats["total_anomaly_count"] / stats["assessable_count"].replace(0, np.nan)
    return stats


def anomaly_sensitivity(results: pd.DataFrame) -> pd.DataFrame:
    assessed = results.loc[results["anomaly_score"].notna()]
    rows = []
    for multiplier in (1.5, 3.0):
        lower, upper = _log_fences(assessed, multiplier)
        high = assessed["log_price"].gt(upper).sum()
        low = assessed["log_price"].lt(lower).sum()
        rows.append({
            "iqr_multiplier": multiplier, "assessable_count": len(assessed),
            "high_anomaly_count": high, "low_anomaly_count": low, "total_anomaly_count": high + low,
            "flag_rate_pct": 100 * (high + low) / len(assessed) if len(assessed) else np.nan,
        })
    return pd.DataFrame(rows)


def select_anomaly_examples(candidates: pd.DataFrame) -> pd.DataFrame:
    candidates = candidates.reset_index(drop=True)
    examples = candidates.drop_duplicates(CONTEXT).head(5)
    if len(examples) and examples["anomaly_status"].nunique() == 1:
        other = candidates.loc[candidates["anomaly_status"].ne(examples.iloc[0]["anomaly_status"])].head(1)
        if len(other):
            remaining = candidates.loc[~candidates.set_index(CONTEXT).index.isin(other.set_index(CONTEXT).index)]
            examples = pd.concat([remaining.drop_duplicates(CONTEXT).head(4), other])
    remaining = candidates.drop(index=examples.index)
    return pd.concat([examples, remaining.head(5 - len(examples))]).sort_index()


def write_anomaly_charts(
    results: pd.DataFrame, candidates: pd.DataFrame, examples: pd.DataFrame, output_dir: Path,
) -> None:
    severity = go.Figure()
    for status, (label, color) in DIRECTIONS.items():
        cases = candidates.loc[candidates["anomaly_status"].eq(status)]
        severity.add_scatter(
            x=cases["median_gap_pct"].tolist(), y=cases["anomaly_score"].tolist(),
            name=label, mode="markers", marker={"color": color, "size": 8, "opacity": .75},
            customdata=cases[["id", *CONTEXT, "Agancy", "Airline_Code", "price",
                              "group_median_price", "group_observation_count"]].to_numpy().tolist(),
            hovertemplate=("Record %{customdata[0]} · %{customdata[1]} · %{customdata[2]}"
                           "<br>Agency %{customdata[3]} · Airline %{customdata[4]}"
                           "<br>Offered price: %{customdata[5]:,.0f}<br>Group median: %{customdata[6]:,.0f}"
                           "<br>Group size: %{customdata[7]}<br>Median gap: %{x:+.2f}%"
                           "<br>Anomaly score: %{y:.2f}<extra></extra>"),
        )
    severity.add_hline(y=1.5, line_dash="dot", line_color="#576577")
    severity.update_layout(
        xaxis_title="Signed difference from group median price (%)",
        yaxis={"title": "Anomaly score (log scale)", "type": "log", "tickvals": [1.5, 2, 3, 5, 10, 20, 40]},
    )

    distributions = make_subplots(
        rows=1, cols=max(1, len(examples)),
        subplot_titles=[f"{case.route.replace(' -> ', ' → ')}<br>{case.cabin_normalized}"
                        for case in examples.itertuples()],
    )
    shown = set()
    for column, case in enumerate(examples.itertuples(), start=1):
        group = results.loc[results["route"].eq(case.route) & results["cabin_normalized"].eq(case.cabin_normalized)]
        bounds = f"Lower fence: {case.lower_log_fence:.5f}<br>Upper fence: {case.upper_log_fence:.5f}"
        distributions.add_trace(go.Box(
            x=["Log price"], q1=[case.log_q1], median=[group["log_price"].median()], q3=[case.log_q3],
            lowerfence=[case.lower_log_fence], upperfence=[case.upper_log_fence], boxpoints=False,
            fillcolor="rgba(29, 100, 133, 0.14)", line={"color": "#576577"}, showlegend=False,
            hovertemplate=bounds + "<extra></extra>",
        ), row=1, col=column)
        label, color = DIRECTIONS[case.anomaly_status]
        distributions.add_trace(go.Scatter(
            x=["Log price"], y=[case.log_price], mode="markers", name=label, legendgroup=label,
            marker={"color": color, "size": 12, "symbol": "diamond"}, showlegend=label not in shown,
            hovertemplate=(f"Record {case.id}<br>Offered price: {case.price:,}"
                           f"<br>Group median: {case.group_median_price:,.0f}"
                           f"<br>Group size: {case.group_observation_count}<br>Anomaly score: {case.anomaly_score:.2f}"
                           f"<br>Log price: %{{y:.5f}}<br>{bounds}<extra></extra>"),
        ), row=1, col=column)
        shown.add(label)
    distributions.update_xaxes(showticklabels=False)
    distributions.update_yaxes(tickformat=".2f")
    distributions.update_yaxes(title_text="Natural log of offered price", row=1, col=1)

    charts = (
        (severity, "anomaly_scores", "Contextual price anomalies by direction and score",
         "Dotted line: threshold 1.5. A very small positive log-price IQR can amplify scores. Hover prices use original units.", 112),
        (distributions, "anomaly_examples", "Contextual price anomaly examples",
         "Boxes show Q1–Q3 and the median; whiskers show the theoretical fences. Panels use separate log-price scales.", 155),
    )
    for figure, filename, title, subtitle, top_margin in charts:
        figure.update_layout(
            template="plotly_white", height=520, title={"text": title, "subtitle": {"text": subtitle}},
            font={"family": "Arial, sans-serif", "size": 14, "color": "#162438"},
            margin={"l": 77, "r": 35, "t": top_margin, "b": 80},
            legend={"orientation": "h", "y": -0.17},
        )
        figure.write_html(output_dir / f"{filename}.html", full_html=True, include_plotlyjs=True,
                          config={"displaylogo": False})

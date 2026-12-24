from pathlib import Path
from zipfile import BadZipFile

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from openpyxl.utils.exceptions import InvalidFileException

from src import metrics
from src.anomalies import HIGH, LOW, detect_price_anomalies
from src.data_loader import input_path, load_tickets
from src.preprocessing import prepare_data
from src.price_trends import MILLION_TOMAN, eligible_offerings, price_summary
from src.price_gaps import screen_price_gaps


TEAL = "#176c72"
PRICE_AXIS = "Offered price (million toman)"
PRICE_HOVER = ("Observations: %{customdata[0]:,.0f}<br>Median: %{customdata[1]:,.2f}"
               "<br>Q1: %{customdata[2]:,.2f}<br>Q3: %{customdata[3]:,.2f} million toman<extra></extra>")


@st.cache_data(show_spinner="Preparing offerings and full-dataset screening results…", max_entries=1)
def load_dashboard(path: Path | None, modified_ns: int, size: int):
    prepared = prepare_data(load_tickets(path))
    if prepared["id"].hasnans or not prepared["id"].is_unique:
        raise ValueError("Observation IDs must be complete and unique")
    return prepared, screen_price_gaps(prepared), detect_price_anomalies(prepared)


def sidebar_filters(prepared):
    selections = {}
    defaults = {}
    with st.sidebar:
        st.header("Filters")
        for field, column, label in [
            ("flight_date_range", "flight_date", "Flight Date Range"),
            ("crawl_date_range", "crawled_at", "Crawl Date Range"),
        ]:
            dates = prepared[column].dropna()
            if dates.empty:
                st.caption(f"{label} unavailable")
                continue
            bounds = (dates.min().date(), dates.max().date())
            defaults[field] = bounds
            selected = st.date_input(label, bounds, min_value=bounds[0], max_value=bounds[1], key=field)
            if selected != bounds:
                selections[field] = selected
        for field, column, label in [
            ("routes", "route", "Directed Route"), ("airlines", "Airline_Code", "Airline"),
            ("agencies", "Agancy", "Agency"), ("cabins", "cabin_normalized", "Cabin"),
        ]:
            options = sorted(prepared[column].dropna().unique(), key=lambda value: (isinstance(value, str), value))
            defaults[field] = []
            selections[field] = st.multiselect(label, options, key=field, placeholder=f"All {field}")
        st.button("Reset Filters", on_click=st.session_state.update, args=(defaults,), width="stretch")
    return metrics.filter_observations(prepared, **selections)


def number(value, suffix=""):
    return f"{value:,.2f}{suffix}" if pd.notna(value) else "N/A"


def show_overview(filtered):
    kpis = metrics.overview_kpis(filtered)
    st.subheader("Market overview")
    cards = st.columns([1.2, 1.2, 1, 1.95, .8, .8])
    for card, (field, value) in zip(cards, kpis.items()):
        monetary = field == "median_offered_price"
        label = "Median price (million toman)" if monetary else field.replace("_", " ").title()
        card.metric(label, number(value / MILLION_TOMAN) if monetary else f"{value:,}",
                    border=True, help="Assumes the source prices are in IRR." if monetary else None)


def show_chart(fig, x_title, y_title):
    fig.update_layout(height=295, margin=dict(l=4, r=12, t=8, b=4), showlegend=False,
                      xaxis_title=x_title, yaxis_title=y_title, bargap=0.32, colorway=[TEAL])
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False, "scrollZoom": False})


def supply_chart(data, field, label):
    if data.empty:
        st.caption("No complete flight keys in this selection.")
        return
    airline = field == "Airline_Code"
    hover = "%{y}<br>Distinct keys: %{x:,}"
    if airline:
        hover += "<br>Directed routes: %{customdata[0]:,}<br>Observations: %{customdata[1]:,}"
    fig = go.Figure(go.Bar(y=data[field].astype(str), x=data.distinct_flight_keys, orientation="h",
                           customdata=data[["distinct_routes", "observation_count"]] if airline else None,
                           marker_color=TEAL, hovertemplate=hover + "<extra></extra>"))
    fig.update_yaxes(type="category", autorange="reversed")
    show_chart(fig, "Distinct observed flight keys", label)


def display_prices(stats):
    return stats.assign(**{field: stats[field] / MILLION_TOMAN for field in ("median_price", "q1_price", "q3_price")})


def interval_chart(stats, field, label):
    if stats.empty:
        st.caption("No valid offered prices in this selection.")
        return
    data = display_prices(stats)
    fig = go.Figure(go.Scatter(
        x=data.median_price, y=data[field], mode="markers", marker=dict(color=TEAL, size=9),
        error_x=dict(type="data", symmetric=False, array=data.q3_price - data.median_price,
                     arrayminus=data.median_price - data.q1_price, color=TEAL),
        customdata=data[["observation_count", "median_price", "q1_price", "q3_price"]],
        hovertemplate="%{y}<br>" + PRICE_HOVER,
    ))
    fig.update_yaxes(type="category", autorange="reversed")
    if field == "Agancy":
        fig.update_yaxes(tickmode="array", tickvals=data[field],
                         ticktext=[f"{agency} (n={count:,})" for agency, count in
                                   zip(data[field], data.observation_count)])
    show_chart(fig, PRICE_AXIS, label)


def lead_chart(filtered):
    data = display_prices(price_summary(eligible_offerings(filtered)).iloc[::-1])
    present = data.observation_count.gt(0)
    if not present.any():
        st.caption("No valid prices observed before departure in this selection.")
        return
    fig = go.Figure()
    for _, segment in data[present].groupby((~present).cumsum()[present]):
        x = segment.index.tolist()
        if len(segment) == 1:
            fig.add_scatter(x=x * 2, y=[segment.q1_price.iloc[0], segment.q3_price.iloc[0]],
                            mode="lines", line=dict(color=TEAL, width=2), hoverinfo="skip")
        else:
            fig.add_scatter(x=x + x[::-1], y=[*segment.q1_price, *segment.q3_price.iloc[::-1]],
                            mode="lines", line=dict(width=0), fill="toself", fillcolor="rgba(23,108,114,0.16)",
                            hoverinfo="skip")
    fig.add_scatter(x=data.index.tolist(), y=data.median_price, mode="lines+markers", connectgaps=False,
                    line=dict(color=TEAL), customdata=data[["observation_count", "median_price", "q1_price", "q3_price"]],
                    hovertemplate="%{x}<br>" + PRICE_HOVER)
    fig.update_xaxes(type="category", categoryorder="array", categoryarray=data.index.tolist(),
                     tickmode="array", tickvals=data.index.tolist(), range=[-0.5, len(data) - 0.5])
    show_chart(fig, "Lead time before departure", PRICE_AXIS)


def descriptive_charts(filtered):
    st.subheader("Supply and pricing")
    left, right = st.columns(2)
    with left.container(border=True):
        st.markdown("#### Observed flight supply by route")
        st.caption("Top routes by distinct complete schedule keys.")
        supply_chart(metrics.observed_supply_by_route(filtered), "route", "Directed route")
    with right.container(border=True):
        st.markdown("#### Distinct offered prices")
        frequency, counts = metrics.distinct_offered_prices(filtered)
        st.caption(f"{counts['eligible_group_count']:,} flight–cabin groups · {counts['multiple_price_group_count']:,} "
                   f"with multiple prices ({number(counts['multiple_price_group_pct'], '%')}).",
                   help="Price differences alone establish neither a violation nor a price change over time.")
        if frequency.empty:
            st.caption("No complete flight–cabin groups with valid prices.")
        else:
            fig = go.Figure(go.Bar(x=frequency.distinct_prices, y=frequency.flight_cabin_groups,
                                   marker_color=TEAL, hovertemplate="%{x} distinct prices<br>%{y:,} groups<extra></extra>"))
            fig.update_xaxes(type="category")
            show_chart(fig, "Distinct offered prices per group", "Flight–cabin groups")
    left, right = st.columns(2)
    with left.container(border=True):
        st.markdown("#### Offered price distribution by route")
        st.caption("Top routes by observation count · median and middle 50% of prices.")
        interval_chart(metrics.price_distribution_by_route(filtered), "route", "Directed route")
    with right.container(border=True):
        st.markdown("#### Observed flight supply by airline")
        st.caption("Top airline codes by distinct complete schedule keys.")
        supply_chart(metrics.observed_supply_by_airline(filtered), "Airline_Code", "Airline code")
    left, right = st.columns(2)
    with left.container(border=True):
        st.markdown("#### Agency pricing comparison")
        st.caption("Median and middle 50% · route and cabin mix can differ by agency.")
        interval_chart(metrics.agency_price_comparison(filtered), "Agancy", "Agency code")
    with right.container(border=True):
        st.markdown("#### Offered price by lead time")
        st.caption("Cross-sectional medians · bands or bars show the middle 50% of offered prices.")
        lead_chart(filtered)


def screening_panel(summary, candidates, anomaly=False):
    st.markdown("#### Contextual price anomalies" if anomaly else "#### Cross-agency price screening")
    if anomaly:
        st.caption("Route and cabin groups with ≥20 observations and positive log-price IQR. "
                   "Fences use 1.5× IQR. Very small positive IQR can produce extreme scores.")
    else:
        st.caption("Same schedule key and cabin, different agencies, crawled within 60 minutes. "
                   "A flag requires an offer at least 30% above its lowest comparable price.")
    cards = st.columns(4)
    for card, field, label in zip(cards, ["flagged_count", "assessable_count", "assessment_coverage_pct", "flag_rate_pct"],
                                  ["Flagged", "Assessable", "Assessment coverage", "Flag rate among assessable"]):
        value = summary[field]
        card.metric(label, number(value, "%") if field.endswith("pct") else f"{value:,}")
    if anomaly:
        st.markdown(f":orange[**High price**] {summary['high_anomaly_count']:,}  ·  "
                    f":blue[**Low price**] {summary['low_anomaly_count']:,}")
    if candidates.empty:
        if not summary["visible_observation_count"]:
            message = "No visible observations."
        elif not summary["assessable_count"]:
            message = "No assessable observations in this selection."
        else:
            message = "No flags among the assessable observations."
        st.caption(message)
        return
    fields = {"id": "Record ID", "route": "Route", "cabin_normalized": "Cabin", "Agancy": "Agency",
              "Airline_Code": "Airline"}
    if not anomaly:
        fields["flight_Num"] = "Flight number"
    fields["price"] = "Offered price"
    if anomaly:
        fields.update(group_median_price="Group median", group_observation_count="Group size",
                      anomaly_status="Direction", median_gap_pct="Median gap (%)", anomaly_score="Score")
    else:
        fields.update(reference_agency="Ref. agency", reference_price="Ref. price", crawl_gap_minutes="Crawl gap (min)",
                      relative_gap_pct="Price gap (%)", reference_id="Ref. ID")
    table = candidates[list(fields)].copy()
    for field in ["id", "reference_id", "Airline_Code", "flight_Num"]:
        if field in table:
            table[field] = table[field].astype("string")
    precision = {"crawl_gap_minutes": "%.2f", "relative_gap_pct": "%.2f", "median_gap_pct": "%.2f",
                 "anomaly_score": "%.4f"}
    for field in ["price", "reference_price", "group_median_price"]:
        if field in table:
            table[field] = pd.to_numeric(table[field]) / MILLION_TOMAN
            precision[field] = "%.4f"
    config = {fields[field]: st.column_config.NumberColumn(format=fmt)
              for field, fmt in precision.items() if field in table}
    if anomaly:
        table["anomaly_status"] = table["anomaly_status"].map({HIGH: "High price", LOW: "Low price"})
    st.caption("Candidate prices in million toman, assuming IRR.")
    st.dataframe(table.rename(columns=fields), column_config=config, hide_index=True, height="auto",
                 width="stretch", placeholder="N/A")


def main():
    st.set_page_config(page_title="Airfare Monitor", layout="wide")
    st.title("Airfare Monitor")
    path = input_path()
    try:
        stat = path.stat() if path else None
        prepared, screening, anomalies = load_dashboard(path, stat.st_mtime_ns if stat else 0, stat.st_size if stat else 0)
    except (OSError, ValueError, BadZipFile, InvalidFileException, KeyError) as error:
        st.error(f"Cannot load the Tickets worksheet. {error}")
        st.stop()
    source = "Synthetic demo data" if path is None else f"Workbook · {path.name}"
    st.caption(f"{source} · Listed prices in million toman, assuming IRR. Each observation represents an offer.")
    filtered = sidebar_filters(prepared)
    st.sidebar.caption(f"{len(filtered):,} of {len(prepared):,} observations visible")
    show_overview(filtered)
    if filtered.empty:
        st.info("No observations match these filters. Change a selection or use Reset Filters.")
    else:
        descriptive_charts(filtered)
    st.subheader("Price gaps and statistical anomalies")
    st.caption("Filters select visible records. Matches, reference prices and route–cabin statistics stay fixed "
               "to the full dataset. Flags identify candidates for review.")
    screening_panel(*metrics.price_gap_summary(filtered, screening))
    st.divider()
    screening_panel(*metrics.anomaly_summary(filtered, anomalies), anomaly=True)
    with st.expander("Data quality, methodology and limitations"):
        counts = metrics.data_quality_counts(filtered)
        st.dataframe(pd.Series(counts).rename(index=lambda x: x.replace("_", " ").capitalize())
                     .rename_axis("Quality indicator").reset_index(name="Visible observations"), hide_index=True)
        st.write("Each listing is a crawl observation. Sales and actual departures are unverified. "
                 "The schedule key combines airline, flight number, flight date, origin, destination and "
                 "departure time. Supply requires a complete key. Price summaries use valid prices, and lead-time "
                 "analysis also requires a positive interval on an assumed common clock.")
        st.write("Uneven crawling and sampling affect coverage. Lead-time intervals compare different sets of listings. "
                 "Fare conditions and ground-truth labels are unavailable. Confirming a regulatory violation "
                 "requires separate commercial and legal evidence.")


if __name__ == "__main__":
    main()

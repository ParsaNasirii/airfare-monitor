from collections import defaultdict
from contextlib import closing
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from src.anomalies import (
    HIGH, LOW, anomaly_group_summary, anomaly_sensitivity, detect_price_anomalies,
    select_anomaly_examples, write_anomaly_charts,
)
from src.data_loader import SHEET_NAME, input_path, load_tickets
from src.preprocessing import prepare_data
from src.price_trends import (
    composition_summary, eligible_offerings, normalized_price_summary, price_summary,
    select_routes, write_trend_charts,
)
from src.price_gaps import meets_price_gap_threshold, screen_price_gaps


OUTPUT_DIR = Path(__file__).resolve().parent / "outputs"


def print_temporal_profile(path: Path) -> None:
    """Report workbook cell types, formats, and ranges without parsing text dates."""
    with closing(load_workbook(path, read_only=True, data_only=True)) as workbook:
        rows = workbook[SHEET_NAME].iter_rows()
        headers = [cell.value for cell in next(rows)]
        columns = {headers.index(name): name for name in ("flight_date", "crawled_at")}
        observed = defaultdict(list)
        for row in rows:
            for index, name in columns.items():
                cell = row[index]
                if cell.value is not None and cell.value != "":
                    key = (name, cell.data_type, type(cell.value).__name__, cell.number_format)
                    observed[key].append(cell.value)

    print("\nRaw temporal ranges and Excel representations (time zones unknown)")
    for (name, cell_type, value_type, number_format), values in observed.items():
        range_kind = "lexical range" if value_type == "str" else "range"
        print(f"  {name}: {min(values)} to {max(values)} ({range_kind})")
        print(f"    {len(values):,} cells, openpyxl type {cell_type!r} ({value_type}), "
              f"Excel format {number_format!r}")


def print_preparation_summary(raw: pd.DataFrame, prepared: pd.DataFrame) -> None:
    print(f"\nPreparation: {len(raw):,} input records, {len(prepared):,} prepared records")
    added = prepared.columns.difference(raw.columns, sort=False)
    temporal = ["flight_date", "dep_time", "arr_time", "crawled_at"]
    print("\nPrepared temporal and added columns (pandas dtypes)")
    print(prepared.dtypes.loc[[*temporal, *added]].to_string())

    complete = prepared["has_complete_flight_key"]
    print(f"\nFlight keys: {complete.sum():,} complete, {(~complete).sum():,} incomplete, "
          f"{prepared['flight_key'].nunique():,} distinct complete keys")
    print(f"Aircraft values missing: {prepared['aircraft'].isna().sum():,}")
    print("\nOffering records by normalized cabin")
    print(prepared["cabin_normalized"].value_counts(dropna=False).to_string())

    lead = prepared["lead_time_hours"]
    print(f"\nLead time: {lead.gt(0).sum():,} positive, {lead.eq(0).sum():,} zero, "
          f"{lead.lt(0).sum():,} negative, {lead.isna().sum():,} missing")
    print(f"Lead time range: {lead.min():,.6f} to {lead.max():,.6f} hours "
          f"({lead.min() * 3600:,.3f} to {lead.max() * 3600:,.3f} seconds)")

    valid_price = prepared["has_valid_price"]
    print(f"\nInvalid prices: {(~valid_price).sum():,}")
    prices = pd.DataFrame({
        "Original units": prepared["price"].where(valid_price),
        "Toman (assuming IRR)": prepared["price_toman"],
    })
    print("Price statistics for valid prices")
    print(prices.describe().to_string(float_format="{:,.2f}".format))


def run_price_screening(prepared: pd.DataFrame) -> None:
    screened = screen_price_gaps(prepared)
    status = screened["screening_status"]
    ineligible = status.eq("ineligible").sum()
    eligible = len(screened) - ineligible
    assessable = screened["comparable_offer_count"].gt(0)
    pair_count = screened["comparable_offer_count"].sum() // 2
    flagged = screened.loc[status.eq("flagged")].sort_values(
        "relative_gap_pct", ascending=False, kind="stable",
    )
    print("\nCross-agency price screening (60 minutes, 30% threshold)")
    print(f"Records: {len(screened):,} total, {eligible:,} eligible, {ineligible:,} ineligible")
    print(f"Comparable pairs: {pair_count:,} unordered; {assessable.sum():,} assessable records, "
          f"{status.eq('unmatched').sum():,} unmatched eligible records")
    print(f"Results: {len(flagged):,} flagged, {status.eq('below_threshold').sum():,} below threshold")
    print(f"Assessable coverage: {percentage(assessable.sum(), len(screened)):.2f}% of all records, "
          f"{percentage(assessable.sum(), eligible):.2f}% of eligible records")
    print(f"Screening rate among assessable records: {percentage(len(flagged), assessable.sum()):.2f}%")
    by_agency = screened.assign(assessable=assessable, flagged=status.eq("flagged"))
    print("\nFlagged and assessable offering records by agency")
    print(by_agency.groupby("Agancy")[["flagged", "assessable"]].sum().to_string())
    print("\nFive highest-ranked candidates and observed references (original price units)")
    print(flagged[[
        "id", "reference_id", "route", "Agancy", "reference_agency", "price", "reference_price",
        "crawled_at", "reference_crawled_at", "crawl_gap_minutes", "relative_gap_pct",
    ]].head(5).to_string(index=False, float_format="{:.2f}".format))
    flagged.to_csv(OUTPUT_DIR / "price_gap_candidates.csv", index=False)

    sensitivity = []
    for window in (15, 30, 60, 120):
        window_results = screened if window == 60 else screen_price_gaps(prepared, window_minutes=window)
        comparable = window_results["comparable_offer_count"]
        matches = window_results.loc[comparable.gt(0)]
        for threshold in (20, 30, 50, 100):
            count = meets_price_gap_threshold(matches, threshold).sum()
            sensitivity.append({
                "window_minutes": window, "threshold_pct": threshold, "assessable_count": len(matches),
                "comparable_pair_count": comparable.sum() // 2, "flagged_count": count,
                "screening_rate_pct": percentage(count, len(matches)),
            })
    pd.DataFrame(sensitivity).to_csv(OUTPUT_DIR / "price_gap_sensitivity.csv", index=False)
    print("\nSaved price_gap_candidates.csv and price_gap_sensitivity.csv")


def percentage(count: int, total: int) -> float:
    return 100 * count / total if total else float("nan")


def run_price_trends(prepared: pd.DataFrame) -> None:
    eligible = eligible_offerings(prepared)
    selected = select_routes(eligible)
    market = price_summary(eligible)
    routes = price_summary(eligible, selected.index)
    composition = composition_summary(eligible)
    normalized, group_count = normalized_price_summary(eligible)

    print(f"\nPrice trends: {len(eligible):,} eligible, {len(prepared) - len(eligible):,} excluded "
          f"of {len(prepared):,} observations")
    print("\nMarket prices by lead time (original units)")
    print(market.to_string(float_format="{:,.2f}".format))
    print("\nSelected directed routes by eligible observations")
    print(selected.to_string())
    print("\nSelected route prices by lead time (original units)")
    print(routes.to_string(float_format="{:,.2f}".format))

    leaders = (
        composition.sort_values("observation_count", ascending=False, kind="stable")
        .drop_duplicates(["lead_time_interval", "dimension"])
        .sort_values(["lead_time_interval", "dimension"])
    )
    print("\nLargest agency, cabin, and route shares in each interval (%)")
    print(leaders.drop(columns="eligible_count").to_string(index=False, float_format="{:.2f}".format))

    covered = normalized["observation_count"].sum()
    print(f"\nNormalization: {group_count:,} groups, {covered:,} observations "
          f"({percentage(covered, len(eligible)):.2f}% of eligible)")
    print(normalized.to_string(formatters={
        "restricted_median_price": "{:,.2f}".format,
        "median_index": "{:.4f}".format, "q1_index": "{:.4f}".format, "q3_index": "{:.4f}".format,
        "coverage_pct": "{:.2f}".format,
    }))

    complete = eligible.loc[eligible["has_complete_flight_key"]]
    repeated = complete.groupby(["flight_key", "Agancy", "cabin_normalized"], observed=True).size()
    repeated = repeated.loc[repeated.gt(1)]
    print(f"\nRepeat coverage: {repeated.sum():,} of {len(complete):,} complete-key observations "
          f"belong to {len(repeated):,} repeated schedule–agency–cabin groups")

    market.to_csv(OUTPUT_DIR / "market_price_trend.csv")
    routes.to_csv(OUTPUT_DIR / "route_price_trends.csv")
    composition.to_csv(OUTPUT_DIR / "lead_time_composition.csv", index=False)
    normalized.to_csv(OUTPUT_DIR / "normalized_price_trend.csv")
    write_trend_charts(market, routes, normalized, OUTPUT_DIR)
    print(f"\nSaved four price trend CSVs and three standalone Plotly charts in {OUTPUT_DIR}")


def run_anomaly_detection(prepared: pd.DataFrame) -> None:
    results = detect_price_anomalies(prepared)
    groups = anomaly_group_summary(results)
    sensitivity = anomaly_sensitivity(results)
    counts = results["anomaly_status"].value_counts()
    ineligible = counts.get("ineligible", 0)
    small = counts.get("insufficient_group_size", 0)
    zero = counts.get("zero_iqr", 0)
    eligible = len(results) - ineligible
    assessed = eligible - small - zero
    group_status = groups["assessment_status"]
    assessed_groups = group_status.eq("assessable")
    candidates = results.loc[results["anomaly_status"].isin([HIGH, LOW])].sort_values(
        ["anomaly_score", "id"], ascending=[False, True], kind="stable",
    )
    examples = select_anomaly_examples(candidates)

    print(f"\nContextual log-IQR: {len(results):,} observations, {eligible:,} eligible, {ineligible:,} ineligible")
    print(f"Route–cabin groups: {len(groups):,} eligible, "
          f"{group_status.ne('insufficient_group_size').sum():,} meet the minimum size (20)")
    print(f"Insufficient-size observations: {small:,}; zero-IQR observations: {zero:,} "
          f"in {group_status.eq('zero_iqr').sum():,} groups")
    print(f"Assessable: {assessed:,} observations in {assessed_groups.sum():,} groups "
          f"({percentage(assessed, eligible):.2f}% of eligible, {percentage(assessed, len(results)):.2f}% of total)")
    print(f"Within fences: {counts.get('within_fences', 0):,}; high anomalies: {counts.get(HIGH, 0):,}; "
          f"low anomalies: {counts.get(LOW, 0):,}; total flag rate: {percentage(len(candidates), assessed):.2f}%")
    narrow = groups.loc[assessed_groups & groups["log_iqr"].lt(.05)]
    print(f"Very small positive log-IQR (<0.05): {len(narrow):,} groups, "
          f"{narrow['total_anomaly_count'].sum():,} flags")
    print("\nAnomaly sensitivity")
    print(sensitivity.to_string(index=False, float_format="{:.2f}".format))
    print("\nSelected anomalies (price and median in original units)")
    print(examples[[
        "id", "route", "cabin_normalized", "Agancy", "price", "group_median_price",
        "group_observation_count", "log_iqr", "anomaly_score", "median_gap_pct", "anomaly_status",
    ]].to_string(index=False, float_format="{:,.4f}".format))

    candidates.to_csv(OUTPUT_DIR / "anomaly_candidates.csv", index=False)
    groups.to_csv(OUTPUT_DIR / "anomaly_group_summary.csv")
    sensitivity.to_csv(OUTPUT_DIR / "anomaly_sensitivity.csv", index=False)
    write_anomaly_charts(results, candidates, examples, OUTPUT_DIR)
    print(f"\nSaved three anomaly CSVs and two standalone Plotly charts in {OUTPUT_DIR}")


def main() -> None:
    path = input_path()
    if path is None:
        print("Synthetic demo data. Prices and schedules are fictional.")
    tickets = load_tickets(path)
    if not pd.api.types.is_numeric_dtype(tickets["price"]):
        raise ValueError("Price statistics require a numeric price column. Check the original cells.")

    missing = tickets.isna()
    columns = pd.DataFrame({
        "dtype": tickets.dtypes.astype(str),
        "missing_count": missing.sum(),
        "missing_pct": missing.mean() * 100,
        "non_null_distinct": tickets.nunique(),
    }).rename_axis("column")
    prices = (
        tickets["price"].describe(percentiles=[.01, .05, .25, .50, .75, .95, .99])
        .rename(index={"50%": "median", "std": "sample_std"})
        .rename_axis("statistic")
    )

    print(f"Observed airfare offerings: {len(tickets):,} records, {len(tickets.columns)} columns")
    print("\nColumn profile (pandas dtypes)")
    print(columns.to_string(formatters={"missing_pct": "{:.2f}".format}))

    ids = tickets["id"]
    complete_and_unique = ids.notna().all() and ids.is_unique
    print(f"\nRecord IDs: {ids.nunique():,} distinct non-null, {ids.isna().sum():,} missing, "
          f"complete and unique: {complete_and_unique}")
    print(f"Exact duplicate rows after the first, including id: {tickets.duplicated().sum():,}")
    print(f"Exact duplicate rows after the first, excluding id: "
          f"{tickets.drop(columns='id').duplicated().sum():,}")
    routes = tickets[["origin", "dest"]].dropna().drop_duplicates()
    print(f"Distinct directed routes with both endpoints present: {len(routes):,}")

    for name in ("Agancy", "cabin", "Airline_Code"):
        print(f"\nOffering records by {name}")
        print(tickets[name].value_counts(dropna=False).to_string())

    print("\nPrice statistics (original units)")
    print(prices.to_string(float_format="{:,.2f}".format))
    if path is not None:
        print_temporal_profile(path)

    OUTPUT_DIR.mkdir(exist_ok=True)
    columns.to_csv(OUTPUT_DIR / "column_profile.csv")
    prices.to_csv(OUTPUT_DIR / "price_statistics.csv")
    print(f"\nSaved column_profile.csv and price_statistics.csv in {OUTPUT_DIR}")

    prepared = prepare_data(tickets)
    print_preparation_summary(tickets, prepared)
    run_price_screening(prepared)
    run_price_trends(prepared)
    run_anomaly_detection(prepared)


if __name__ == "__main__":
    main()

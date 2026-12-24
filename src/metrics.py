from collections.abc import Collection, Sequence
from datetime import date
from math import nan

import pandas as pd


def filter_observations(
    df: pd.DataFrame,
    *,
    flight_date_range: Sequence[date | str] | None = None,
    crawl_date_range: Sequence[date | str] | None = None,
    routes: Collection[str] | None = None,
    airlines: Collection[int | str] | None = None,
    agencies: Collection[str] | None = None,
    cabins: Collection[str] | None = None,
) -> pd.DataFrame:
    selected = pd.Series(True, index=df.index)
    for column, bounds in (("flight_date", flight_date_range), ("crawled_at", crawl_date_range)):
        if bounds is not None and len(bounds):
            start = pd.Timestamp(bounds[0]).normalize()
            stop = pd.Timestamp(bounds[-1]).normalize() + pd.Timedelta(days=1)
            selected &= df[column].ge(start) & df[column].lt(stop)

    for column, values in (("route", routes), ("Airline_Code", airlines),
                           ("Agancy", agencies), ("cabin_normalized", cabins)):
        if values is not None and len(values):
            selected &= df[column].isin(values)
    return df.loc[selected].copy()


def overview_kpis(df: pd.DataFrame) -> dict[str, int | float]:
    prices = pd.to_numeric(df.loc[df["has_valid_price"], "price"])
    return {
        "observed_offerings": len(df),
        "distinct_flight_keys": df.loc[df["has_complete_flight_key"], "flight_key"].nunique(),
        "directed_routes": df["route"].nunique(),
        "median_offered_price": float(prices.median()) if len(prices) else nan,
        "airlines": df["Airline_Code"].nunique(),
        "agencies": df["Agancy"].nunique(),
    }


def _usable_labels(values: pd.Series) -> pd.Series:
    return values.astype("string").str.strip().ne("").fillna(False)


def observed_supply_by_route(df: pd.DataFrame) -> pd.DataFrame:
    complete = df.loc[df["has_complete_flight_key"]]
    counts = complete.groupby("route", observed=True)["flight_key"].nunique().reset_index(name="distinct_flight_keys")
    return counts.sort_values(["distinct_flight_keys", "route"], ascending=[False, True]).head(10).reset_index(drop=True)


def distinct_offered_prices(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int | float]]:
    eligible = df["has_complete_flight_key"] & df["has_valid_price"] & _usable_labels(df["cabin_normalized"])
    counts = df.loc[eligible].groupby(["flight_key", "cabin_normalized"], observed=True)["price"].nunique()
    frequency = counts.value_counts().sort_index().rename_axis("distinct_prices").reset_index(name="flight_cabin_groups")
    multiple = int(counts.gt(1).sum())
    return frequency, {
        "eligible_group_count": len(counts),
        "multiple_price_group_count": multiple,
        "multiple_price_group_pct": _percentage(multiple, len(counts)),
    }


def _price_statistics(df: pd.DataFrame, column: str) -> pd.DataFrame:
    eligible = df.loc[df["has_valid_price"] & _usable_labels(df[column]), [column, "price"]].copy()
    eligible["price"] = pd.to_numeric(eligible["price"])
    prices = eligible.groupby(column, observed=True)["price"]
    return pd.DataFrame({
        "observation_count": prices.size(),
        "median_price": prices.median(),
        "q1_price": prices.quantile(.25, interpolation="linear"),
        "q3_price": prices.quantile(.75, interpolation="linear"),
    }).reset_index()


def price_distribution_by_route(df: pd.DataFrame) -> pd.DataFrame:
    stats = _price_statistics(df, "route")
    return stats.sort_values(["observation_count", "route"], ascending=[False, True]).head(10).reset_index(drop=True)


def observed_supply_by_airline(df: pd.DataFrame) -> pd.DataFrame:
    complete = df.loc[df["has_complete_flight_key"]]
    stats = complete.groupby("Airline_Code", observed=True, as_index=False).agg(
        distinct_flight_keys=("flight_key", "nunique"),
        distinct_routes=("route", "nunique"),
        observation_count=("id", "size"),
    )
    return stats.sort_values(["distinct_flight_keys", "Airline_Code"], ascending=[False, True]).head(10).reset_index(drop=True)


def agency_price_comparison(df: pd.DataFrame) -> pd.DataFrame:
    return _price_statistics(df, "Agancy")


def _percentage(numerator: int, denominator: int) -> float:
    return 100 * numerator / denominator if denominator else nan


def _visible_results(filtered: pd.DataFrame, full_results: pd.DataFrame) -> pd.DataFrame:
    for ids in (filtered["id"], full_results["id"]):
        if ids.hasnans or not ids.is_unique:
            raise ValueError("Observation IDs must be complete and unique")
    visible = full_results.loc[full_results["id"].isin(filtered["id"])]
    if len(visible) != len(filtered):
        raise ValueError("Fixed-reference results must cover every visible observation ID")
    return visible


def _assessment_metrics(visible: int, assessable: int, flagged: int) -> dict[str, int | float]:
    return {
        "visible_observation_count": visible,
        "assessable_count": assessable,
        "flagged_count": flagged,
        "assessment_coverage_pct": _percentage(assessable, visible),
        "flag_rate_pct": _percentage(flagged, assessable),
    }


def price_gap_summary(
    filtered: pd.DataFrame, full_screening: pd.DataFrame,
) -> tuple[dict[str, int | float], pd.DataFrame]:
    visible = _visible_results(filtered, full_screening)
    status = visible["screening_status"]
    assessable = int(status.isin(["flagged", "below_threshold"]).sum())
    candidates = visible.loc[status.eq("flagged")].sort_values(["relative_gap_pct", "id"], ascending=[False, True])
    return _assessment_metrics(len(visible), assessable, len(candidates)), candidates


def anomaly_summary(
    filtered: pd.DataFrame, full_anomalies: pd.DataFrame,
) -> tuple[dict[str, int | float], pd.DataFrame]:
    visible = _visible_results(filtered, full_anomalies)
    status = visible["anomaly_status"]
    directions = ["high_price_anomaly", "low_price_anomaly"]
    assessable = int(status.isin(["within_fences", *directions]).sum())
    candidates = visible.loc[status.isin(directions)].sort_values(["anomaly_score", "id"], ascending=[False, True])
    metrics = _assessment_metrics(len(visible), assessable, len(candidates))
    metrics["high_anomaly_count"] = int(status.eq(directions[0]).sum())
    metrics["low_anomaly_count"] = int(status.eq(directions[1]).sum())
    return metrics, candidates


def data_quality_counts(df: pd.DataFrame) -> dict[str, int]:
    lead = df["lead_time_hours"]
    return {
        "missing_flight_numbers": int(df["flight_Num"].isna().sum()),
        "incomplete_flight_keys": int((~df["has_complete_flight_key"]).sum()),
        "missing_aircraft": int(df["aircraft"].isna().sum()),
        "negative_lead_times": int(lead.lt(0).sum()),
        "zero_lead_times": int(lead.eq(0).sum()),
        "missing_lead_times": int(lead.isna().sum()),
        "invalid_prices": int((~df["has_valid_price"]).sum()),
    }

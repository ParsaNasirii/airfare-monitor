from fractions import Fraction
from math import isfinite

import numpy as np
import pandas as pd


MATCH_COLUMNS = ["flight_key", "cabin_normalized"]
OFFER_COLUMNS = [
    "id", "flight_key", "route", "Airline_Code", "flight_Num", "cabin_normalized",
    "departure_at", "Agancy", "price", "crawled_at",
]
REFERENCE_COLUMNS = {
    "id": "reference_id",
    "Agancy": "reference_agency",
    "price": "reference_price",
    "crawled_at": "reference_crawled_at",
}


def meets_price_gap_threshold(matches: pd.DataFrame, threshold_pct: float) -> pd.Series:
    if not isfinite(threshold_pct) or threshold_pct < 0:
        raise ValueError("threshold_pct must be finite and nonnegative")
    minimum_ratio = 1 + Fraction(str(threshold_pct)) / 100
    prices = matches[["price", "reference_price"]].itertuples(index=False, name=None)
    return pd.Series(
        (Fraction(str(price)) >= minimum_ratio * Fraction(str(reference))
         for price, reference in prices),
        index=matches.index,
        dtype=bool,
    )


def screen_price_gaps(
    df: pd.DataFrame, window_minutes: int = 60, threshold_pct: float = 30,
) -> pd.DataFrame:
    if not isfinite(window_minutes) or window_minutes < 0:
        raise ValueError("window_minutes must be finite and nonnegative")

    lead = df["lead_time_hours"]
    agency = df["Agancy"].astype("string").str.strip()
    cabin = df["cabin_normalized"].astype("string").str.strip()
    eligible = (
        df["has_complete_flight_key"] & df["flight_key"].notna()
        & df["has_valid_price"] & np.isfinite(lead) & lead.gt(0)
        & df["crawled_at"].notna() & agency.ne("") & cabin.ne("")
    ).fillna(False).to_numpy(dtype=bool)

    result = df[OFFER_COLUMNS].reset_index(drop=True)
    matching = result.loc[eligible, [*MATCH_COLUMNS, *REFERENCE_COLUMNS]].reset_index(names="row")
    references = matching.astype({"id": object, "price": object}).rename(
        columns={**REFERENCE_COLUMNS, "row": "reference_row"},
    )
    pairs = matching.merge(references, on=MATCH_COLUMNS)
    pairs = pairs.loc[pairs["Agancy"].ne(pairs["reference_agency"])].copy()
    pairs["crawl_gap"] = (pairs["crawled_at"] - pairs["reference_crawled_at"]).abs()
    pairs = pairs.loc[pairs["crawl_gap"].le(pd.Timedelta(minutes=window_minutes))]

    best = (
        pairs.sort_values(["reference_price", "crawl_gap", "reference_id", "reference_row"])
        .drop_duplicates("row").set_index("row")
    )
    result = result.join(best[[*REFERENCE_COLUMNS.values(), "crawl_gap"]])
    result["crawl_gap_minutes"] = result.pop("crawl_gap") / pd.Timedelta(minutes=1)
    result["comparable_offer_count"] = pairs["row"].value_counts().reindex(result.index, fill_value=0)

    assessable = result["comparable_offer_count"].gt(0)
    matches = result.loc[assessable]
    price_gap = matches["price"] - matches["reference_price"]
    result["absolute_price_gap"] = price_gap.abs()
    result["relative_gap_pct"] = (100 * price_gap / matches["reference_price"]).astype(float)
    result["screening_status"] = np.where(eligible, "unmatched", "ineligible")
    result.loc[assessable, "screening_status"] = "below_threshold"
    flagged = meets_price_gap_threshold(matches, threshold_pct)
    result.loc[flagged[flagged].index, "screening_status"] = "flagged"
    result.index = df.index
    return result

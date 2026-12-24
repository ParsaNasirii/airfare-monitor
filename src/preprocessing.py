from datetime import date, datetime, time, timedelta
from math import isfinite
from numbers import Real
from warnings import warn

import numpy as np
import pandas as pd


FLIGHT_KEY_COLUMNS = ("Airline_Code", "flight_Num", "flight_date", "origin", "dest", "dep_time")
CABIN_LABELS = {
    "economy": "Economy",
    "business": "Business",
    "premiumeconomy": "PremiumEconomy",
    "premium economy": "PremiumEconomy",
}


def _as_datetime(value: object) -> date | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    if isinstance(value, datetime):
        return value if value.tzinfo is None else None
    return value if isinstance(value, date) else None


def _as_time(value: object) -> time | None:
    if isinstance(value, str):
        try:
            value = time.fromisoformat(value.strip())
        except ValueError:
            return None
    return value if isinstance(value, time) and value.tzinfo is None else None


def _time_offset(value: time | None) -> timedelta | None:
    if value is None:
        return None
    return timedelta(hours=value.hour, minutes=value.minute, seconds=value.second,
                     microseconds=value.microsecond)


def _finite_number(value: object) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool) and isfinite(value)


def _usable_identifier(value: object) -> bool:
    return bool(value.strip()) if isinstance(value, str) else _finite_number(value)


def prepare_data(df: pd.DataFrame) -> pd.DataFrame:
    prepared = df.copy()
    for column in ("flight_date", "crawled_at"):
        prepared[column] = pd.to_datetime(df[column].map(_as_datetime), errors="coerce")
    prepared["flight_date"] = prepared["flight_date"].dt.normalize()
    for column in ("dep_time", "arr_time"):
        prepared[column] = df[column].map(_as_time).astype(object)
    for column in ("flight_date", "dep_time", "arr_time", "crawled_at"):
        unparsed = (df[column].notna() & prepared[column].isna()).sum()
        if unparsed:
            warn(f"{column}: {unparsed} unparseable values set to missing", stacklevel=2)

    cabin = df["cabin"].astype("string")
    cabin_labels = cabin.str.split().str.join(" ").str.casefold().replace("", pd.NA)
    normalized_cabin = cabin_labels.map(CABIN_LABELS).astype("string")
    unexpected_cabin = cabin_labels.notna() & normalized_cabin.isna()
    if unexpected_cabin.any():
        counts = cabin[unexpected_cabin].value_counts().to_dict()
        warn(f"Unexpected cabin labels retained: {counts}", stacklevel=2)
    prepared["cabin_normalized"] = normalized_cabin.mask(unexpected_cabin, cabin)

    price = df["price"]
    numeric_price = price.where(price.map(_finite_number).astype(bool)).astype(float)
    prepared["has_valid_price"] = numeric_price.gt(0)
    prepared["price_toman"] = (numeric_price / 10).where(prepared["has_valid_price"])

    origin = df["origin"].where(df["origin"].map(_usable_identifier).astype(bool)).astype("string")
    dest = df["dest"].where(df["dest"].map(_usable_identifier).astype(bool)).astype("string")
    prepared["route"] = origin + " -> " + dest
    complete_key = (
        prepared["route"].notna()
        & df["Airline_Code"].map(_usable_identifier).astype(bool)
        & df["flight_Num"].map(_usable_identifier).astype(bool)
        & prepared["flight_date"].notna()
        & prepared["dep_time"].notna()
    )
    components = prepared[list(FLIGHT_KEY_COLUMNS)].itertuples(index=False, name=None)
    prepared["flight_key"] = pd.Series(
        (key if complete else None for key, complete in zip(components, complete_key)),
        index=prepared.index,
        dtype=object,
    )
    prepared["has_complete_flight_key"] = complete_key

    departure_offset = pd.to_timedelta(prepared["dep_time"].map(_time_offset)).astype("timedelta64[us]")
    prepared["departure_at"] = prepared["flight_date"] + departure_offset
    lead_time = (prepared["departure_at"] - prepared["crawled_at"]).dt.total_seconds() / 3600
    prepared["lead_time_hours"] = lead_time
    prepared["has_nonnegative_lead_time"] = np.isfinite(lead_time) & lead_time.ge(0)
    return prepared

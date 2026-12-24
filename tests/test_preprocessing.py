from datetime import date, datetime, time

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from src.preprocessing import prepare_data


def ticket(**changes: object) -> dict[str, object]:
    return {
        "flight_date": date(2026, 11, 3),
        "dep_time": time(0, 0, 30),
        "arr_time": time(1, 15, 44),
        "flight_Num": "007",
        "id": "00042",
        "crawled_at": datetime(2026, 11, 2, 23, 59, 30),
        "Agancy": "NA",
        "origin": "THR",
        "dest": "MHD",
        "price": 1_000,
        "cabin": "Economy",
        "aircraft": "A320",
        "Airline_Code": "01",
        **changes,
    }


def test_preserves_input_order_identifiers_and_raw_values():
    extreme_price = 10_000_000_000
    raw = pd.DataFrame([
        ticket(price=extreme_price, aircraft=None),
        ticket(id=42, flight_Num=7, Airline_Code=1),
    ], index=[9, 3])
    before = raw.copy()

    prepared = prepare_data(raw)

    assert_frame_equal(raw, before)
    untouched = raw.columns.drop(["flight_date", "dep_time", "arr_time", "crawled_at"])
    assert_frame_equal(prepared[untouched], before[untouched])
    assert prepared.at[9, "price_toman"] == extreme_price / 10
    assert prepared["aircraft"].isna().tolist() == [True, False]


def test_normalizes_known_cabins_and_reports_unexpected_labels():
    labels = ["   ECONOMY  ", "bUsInEsS", " premium\t  economy ", "PremiumEconomy", None, "First"]
    raw = pd.DataFrame([ticket(cabin=label) for label in labels])

    with pytest.warns(UserWarning, match=r"Unexpected cabin labels retained.*First"):
        prepared = prepare_data(raw)

    assert prepared["cabin"].equals(raw["cabin"])
    assert prepared["cabin_normalized"].dropna().tolist() == [
        "Economy", "Business", "PremiumEconomy", "PremiumEconomy", "First",
    ]
    assert pd.isna(prepared.at[4, "cabin_normalized"])


def test_converts_valid_prices_and_flags_invalid_prices():
    prices = [125.5, 0, -10, None, float("inf"), float("-inf"), "unknown", "123", True]
    raw = pd.DataFrame([ticket(price=price) for price in prices])

    prepared = prepare_data(raw)

    assert prepared["price"].equals(raw["price"])
    assert prepared["has_valid_price"].tolist() == [True] + [False] * 8
    assert prepared["price_toman"].dropna().tolist() == [12.55]


def test_directed_routes_and_flight_keys_retain_identifier_semantics():
    raw = pd.DataFrame([
        ticket(),
        ticket(origin="MHD", dest="THR"),
        ticket(flight_Num="7"),
        ticket(flight_Num=7),
        ticket(id="different record"),
    ])

    prepared = prepare_data(raw)

    assert prepared["route"].tolist() == ["THR -> MHD", "MHD -> THR", *["THR -> MHD"] * 3]
    assert prepared.at[0, "flight_key"] == (
        "01", "007", pd.Timestamp("2026-11-03"), "THR", "MHD", time(0, 0, 30),
    )
    assert prepared.at[4, "flight_key"] == prepared.at[0, "flight_key"]
    assert prepared["flight_key"].nunique() == 4
    assert prepared["has_complete_flight_key"].all()


def test_missing_or_unusable_key_components_leave_key_missing():
    raw = pd.DataFrame([
        ticket(flight_Num=None), ticket(flight_Num="  "), ticket(origin=None),
        ticket(Airline_Code=float("inf")), ticket(flight_date=None), ticket(dep_time=None),
    ])

    prepared = prepare_data(raw)

    assert prepared["flight_key"].isna().all()
    assert not prepared["has_complete_flight_key"].any()
    assert pd.isna(prepared.at[2, "route"])
    assert prepared.at[0, "route"] == "THR -> MHD"


def test_native_and_iso_temporals_preserve_seconds_and_cross_midnight_lead():
    raw = pd.DataFrame([
        ticket(),
        ticket(flight_date="2026-11-03", dep_time="00:00:30", arr_time="01:15:44",
               crawled_at="2026-11-03T00:00:30"),
        ticket(flight_date=pd.Timestamp("2026-11-03"), dep_time=time(0), arr_time=time(0),
               crawled_at=pd.Timestamp("2026-11-03T00:00:01")),
    ])

    prepared = prepare_data(raw)

    assert prepared["flight_date"].eq(pd.Timestamp("2026-11-03")).all()
    assert prepared["arr_time"].tolist() == [time(1, 15, 44), time(1, 15, 44), time(0)]
    assert prepared.at[2, "dep_time"] == time(0)
    assert prepared["departure_at"].tolist() == [
        pd.Timestamp("2026-11-03T00:00:30"), pd.Timestamp("2026-11-03T00:00:30"),
        pd.Timestamp("2026-11-03T00:00:00"),
    ]
    assert (prepared["lead_time_hours"] * 3600).tolist() == pytest.approx([60, 0, -1])
    assert prepared["has_nonnegative_lead_time"].tolist() == [True, True, False]


def test_missing_and_unparseable_temporals_remain_missing():
    raw = pd.DataFrame([
        ticket(dep_time=None, arr_time=None),
        ticket(dep_time=time(0), crawled_at=None),
        ticket(flight_date="not a date"),
    ])

    with pytest.warns(UserWarning, match=r"flight_date: 1 unparseable"):
        prepared = prepare_data(raw)

    assert pd.isna(prepared.at[0, "arr_time"])
    assert prepared.at[1, "departure_at"] == pd.Timestamp("2026-11-03")
    assert pd.isna(prepared.at[2, "flight_date"])
    assert prepared["lead_time_hours"].isna().all()
    assert not prepared["has_nonnegative_lead_time"].any()

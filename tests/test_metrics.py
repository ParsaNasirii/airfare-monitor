from datetime import date
from math import isnan

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from src.anomalies import detect_price_anomalies
from src.metrics import (
    agency_price_comparison, data_quality_counts, distinct_offered_prices, filter_observations,
    observed_supply_by_airline, observed_supply_by_route, overview_kpis, price_distribution_by_route,
    price_gap_summary, anomaly_summary,
)
from src.price_gaps import screen_price_gaps


def offer(record_id: int, **changes: object) -> dict[str, object]:
    return {
        "id": record_id, "flight_key": ("01", "007", "2026-11-18", "THR", "MHD", "15:00"),
        "route": "THR -> MHD", "Airline_Code": "01", "flight_Num": "007", "cabin_normalized": "Economy",
        "flight_date": pd.Timestamp("2026-11-18"), "departure_at": pd.Timestamp("2026-11-18 15:00"),
        "crawled_at": pd.Timestamp("2026-11-18 12:00"), "Agancy": "a", "price": 100,
        "has_complete_flight_key": True, "has_valid_price": True, "lead_time_hours": 3.0,
        "aircraft": "A320", **changes,
    }


def test_filters_combine_dimensions_and_include_both_date_boundaries():
    raw = pd.DataFrame([
        offer(1, crawled_at=pd.Timestamp("2026-11-16 23:59")),
        offer(2, crawled_at=pd.Timestamp("2026-11-17"), flight_date=pd.Timestamp("2026-11-17")),
        offer(3, Agancy="b", route="MHD -> THR", crawled_at=pd.Timestamp("2026-11-18 23:59:59.999999")),
        offer(4, crawled_at=pd.Timestamp("2026-11-19")),
        offer(5, route="SYZ -> THR"), offer(6, Airline_Code=1), offer(7, Agancy="c"),
        offer(8, cabin_normalized="Business"), offer(9, flight_date=pd.Timestamp("2026-11-19")),
    ], index=[4, 7, 7, 3, 5, 6, 8, 9, 0])
    original = raw.copy()

    selected = filter_observations(
        raw, flight_date_range=(date(2026, 11, 17), date(2026, 11, 18)),
        crawl_date_range=("2026-11-17", "2026-11-18"), routes=["THR -> MHD", "MHD -> THR"],
        airlines=["01"], agencies=["a", "b"], cabins=["Economy"],
    )

    assert_frame_equal(selected, raw.iloc[[1, 2]])
    assert_frame_equal(filter_observations(raw, crawl_date_range=("2026-11-17",)), raw.iloc[[1]])
    assert_frame_equal(filter_observations(raw, routes=[], airlines=[], agencies=[], cabins=[]), raw)
    assert_frame_equal(filter_observations(raw), raw)
    assert_frame_equal(filter_observations(raw, routes=["absent"]), raw.iloc[:0])
    assert_frame_equal(raw, original)


def test_overview_quality_and_price_stats_use_their_own_populations():
    raw = pd.DataFrame([
        offer(1, price=10, lead_time_hours=-1), offer(2, price=20, lead_time_hours=0),
        offer(3, price=30, lead_time_hours=None, flight_key=None, flight_Num=None,
              has_complete_flight_key=False, aircraft=None),
        offer(4, price=40, flight_key=("second",), Agancy="b"),
        offer(5, price=1000, has_valid_price=False, flight_key=("third",), Agancy="c"),
        offer(6, price=50, route=None, Airline_Code=None, Agancy=None, flight_key=None,
              has_complete_flight_key=False),
    ])

    assert overview_kpis(raw) == {
        "observed_offerings": 6, "distinct_flight_keys": 3, "directed_routes": 1,
        "median_offered_price": 30, "airlines": 1, "agencies": 3,
    }
    assert data_quality_counts(raw) == {
        "missing_flight_numbers": 1, "incomplete_flight_keys": 2, "missing_aircraft": 1,
        "negative_lead_times": 1, "zero_lead_times": 1, "missing_lead_times": 1, "invalid_prices": 1,
    }
    assert price_distribution_by_route(raw).iloc[0].to_dict() == {
        "route": "THR -> MHD", "observation_count": 4, "median_price": 25, "q1_price": 17.5, "q3_price": 32.5,
    }
    assert agency_price_comparison(raw).set_index("Agancy").loc["a"].to_dict() == {
        "observation_count": 3, "median_price": 20, "q1_price": 15, "q3_price": 25,
    }
    assert agency_price_comparison(raw)["Agancy"].tolist() == ["a", "b"]
    assert isnan(overview_kpis(raw.iloc[:0])["median_offered_price"])
    assert isnan(overview_kpis(raw.iloc[[4]])["median_offered_price"])
    assert all(value == 0 for key, value in overview_kpis(raw.iloc[:0]).items() if key != "median_offered_price")
    assert all(value == 0 for value in data_quality_counts(raw.iloc[:0]).values())
    assert price_distribution_by_route(raw.iloc[:0]).empty and agency_price_comparison(raw.iloc[:0]).empty


def test_flight_supply_counts_and_dynamic_price_frequency():
    raw = pd.DataFrame([
        *[offer(i, price=10 * i, Agancy="a" if i % 2 else "b") for i in range(1, 6)],
        offer(6, price=50, Agancy="c"), offer(7, cabin_normalized="Business"),
        offer(8, price=200, has_valid_price=False), offer(9, cabin_normalized=" "),
        offer(10, flight_key=None, has_complete_flight_key=False),
    ])

    frequency, summary = distinct_offered_prices(raw)

    assert frequency.to_records(index=False).tolist() == [(1, 1), (5, 1)]
    assert summary == {"eligible_group_count": 2, "multiple_price_group_count": 1, "multiple_price_group_pct": 50}
    assert observed_supply_by_route(raw).to_records(index=False).tolist() == [("THR -> MHD", 1)]
    assert observed_supply_by_airline(raw).to_records(index=False).tolist() == [("01", 1, 1, 9)]
    empty_frequency, empty_summary = distinct_offered_prices(raw.iloc[:0])
    assert empty_frequency.empty and isnan(empty_summary["multiple_price_group_pct"])


def test_top_ten_ranks_ties_deterministically_and_route_prices_by_volume():
    raw = pd.DataFrame([
        *[offer(i, route=f"Airport {i:02} -> Hub", Airline_Code=f"{i:02}", flight_key=(i,), price=100 + i)
          for i in range(11, 0, -1)],
        offer(20, route="Airport 11 -> Hub", Airline_Code="11", flight_key=(11,), price=1),
    ])

    assert observed_supply_by_route(raw)["route"].tolist() == [f"Airport {i:02} -> Hub" for i in range(1, 11)]
    assert observed_supply_by_airline(raw)["Airline_Code"].tolist() == [f"{i:02}" for i in range(1, 11)]
    routes = price_distribution_by_route(raw)
    assert routes["route"].tolist() == ["Airport 11 -> Hub", *[f"Airport {i:02} -> Hub" for i in range(1, 10)]]


def test_price_gap_uses_fixed_reordered_results_and_keeps_external_reference():
    raw = pd.DataFrame([
        offer(9, price=150), offer(2, price=150), offer(3, price=120), offer(4, Agancy="b", price=100),
        offer(5, flight_key=("unmatched",)),
    ])
    full = screen_price_gaps(raw).iloc[::-1]
    visible = filter_observations(raw, agencies=["a"])

    summary, candidates = price_gap_summary(visible, full)

    assert summary == {
        "visible_observation_count": 4, "assessable_count": 3, "flagged_count": 2,
        "assessment_coverage_pct": 75, "flag_rate_pct": pytest.approx(200 / 3),
    }
    assert_frame_equal(candidates, full.set_index("id", drop=False).loc[[2, 9]].set_axis([1, 0]))
    assert candidates["reference_id"].tolist() == [4, 4]
    assert candidates["reference_price"].tolist() == [100, 100]
    assert candidates["reference_agency"].eq("b").all()
    no_matches, _ = price_gap_summary(visible.loc[visible["id"].eq(5)], full)
    assert no_matches["assessment_coverage_pct"] == 0 and isnan(no_matches["flag_rate_pct"])


def test_anomaly_keeps_context_statistics_when_view_has_fewer_than_twenty_records():
    raw = pd.DataFrame([
        *[offer(i, price=99 + i % 4, Agancy="b") for i in range(20)],
        offer(20, price=200), offer(21, price=10), offer(22, price=100), offer(23, route="MHD -> THR"),
    ])
    full = detect_price_anomalies(raw).iloc[::-1]
    visible = filter_observations(raw, agencies=["a"])

    summary, candidates = anomaly_summary(visible, full)

    assert summary == {
        "visible_observation_count": 4, "assessable_count": 3, "flagged_count": 2,
        "assessment_coverage_pct": 75, "flag_rate_pct": pytest.approx(200 / 3),
        "high_anomaly_count": 1, "low_anomaly_count": 1,
    }
    assert_frame_equal(candidates, full.loc[[21, 20]])
    assert candidates["group_observation_count"].eq(23).all()
    assert candidates["anomaly_score"].notna().all()
    only_small, _ = anomaly_summary(visible.loc[visible["id"].eq(23)], full)
    assert only_small["assessment_coverage_pct"] == 0 and isnan(only_small["flag_rate_pct"])


@pytest.mark.parametrize("calculate, method", [(price_gap_summary, screen_price_gaps), (anomaly_summary, detect_price_anomalies)])
def test_screening_empty_and_invalid_id_links(calculate, method):
    raw = pd.DataFrame([offer(1)])
    full = method(raw)

    counts, candidates = calculate(raw.iloc[:0], full)

    assert candidates.empty and candidates.columns.equals(full.columns)
    assert counts["visible_observation_count"] == counts["assessable_count"] == counts["flagged_count"] == 0
    assert isnan(counts["assessment_coverage_pct"]) and isnan(counts["flag_rate_pct"])
    with pytest.raises(ValueError, match="unique"):
        calculate(raw, pd.concat([full, full]))
    with pytest.raises(ValueError, match="cover every visible"):
        calculate(raw, full.iloc[:0])

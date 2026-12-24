import math

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from src.anomalies import HIGH, LOW, anomaly_group_summary, anomaly_sensitivity, detect_price_anomalies


def offer(price: float, **fields: object) -> dict[str, object]:
    return {
        "id": "0007", "flight_key": (7, "003"), "route": "A -> B", "cabin_normalized": "Economy",
        "Agancy": "agency", "Airline_Code": 7, "flight_Num": "003", "departure_at": pd.NaT,
        "crawled_at": pd.NaT, "lead_time_hours": 2.0, "price": price, "has_valid_price": True,
        **fields,
    }


def test_eligibility_identity_order_and_minimum_group_size():
    raw = pd.DataFrame([
        offer(30, flight_key=None, flight_Num=None),
        *[offer(price, id=str(price)) for price in range(31, 50)],
        *[offer(price, route="B -> A") for price in range(31, 50)],
        offer(0, has_valid_price=False), offer(100, lead_time_hours=0),
        offer(100, lead_time_hours=-1), offer(100, lead_time_hours=np.inf),
        offer(100, lead_time_hours=np.nan), offer(100, route=" "), offer(100, cabin_normalized=None),
    ])
    raw.index = raw.index // 2
    original = raw.copy()

    results = detect_price_anomalies(raw)

    assert_frame_equal(raw, original)
    assert results.index.equals(raw.index) and results["id"].equals(raw["id"])
    assert results["anomaly_status"].tolist() == ["within_fences"] * 20 + ["insufficient_group_size"] * 19 + ["ineligible"] * 7
    assert results["group_observation_count"].iloc[:39].tolist() == [20] * 20 + [19] * 19
    assert results.iloc[0]["flight_key"] is None
    assert results.iloc[20:]["anomaly_score"].isna().all()
    assert results.iloc[39:]["group_observation_count"].isna().all()


def test_quartiles_are_interpolated_after_natural_log():
    raw = pd.DataFrame([offer(price) for price in (1, 4, 16, 64)])
    results = detect_price_anomalies(raw, min_group_size=4)
    row = results.iloc[0]

    assert row.log_price == 0
    assert row.group_median_price == 10
    assert row.log_q1 == pytest.approx(math.log(4) * .75)
    assert row.log_q3 == pytest.approx(math.log(4) * 2.25)
    assert row.log_iqr == pytest.approx(math.log(4) * 1.5)
    assert row.lower_price_fence == pytest.approx(1 / 8)
    assert row.upper_price_fence == pytest.approx(512)


def test_two_sided_scores_fence_equality_and_sensitivity_subset():
    raw = pd.DataFrame([offer(math.exp(log), id=str(i)) for i, log in enumerate([-7, -2, 6, 8, *[1] * 8, *[3] * 8])])
    results = detect_price_anomalies(raw)
    stricter = detect_price_anomalies(raw, iqr_multiplier=3)

    assert results["anomaly_status"].iloc[:4].tolist() == [LOW, "within_fences", "within_fences", HIGH]
    assert results["lower_log_fence"].iloc[0] == pytest.approx(-2)
    assert results["upper_log_fence"].iloc[0] == pytest.approx(6)
    assert results["anomaly_score"].iloc[:5].tolist() == pytest.approx([4, 1.5, 1.5, 2.5, 0])
    median = (math.e + math.exp(3)) / 2
    assert results["median_gap_pct"].iloc[:2].tolist() == pytest.approx([
        100 * (math.exp(-7) / median - 1), 100 * (math.exp(-2) / median - 1),
    ])
    flags = results["anomaly_status"].isin([HIGH, LOW])
    strict_flags = stricter["anomaly_status"].isin([HIGH, LOW])
    assert strict_flags.sum() == 1 and not (strict_flags & ~flags).any()
    assert anomaly_sensitivity(results)["total_anomaly_count"].tolist() == [2, 1]


def test_zero_iqr_leaves_scores_fences_and_group_rate_undefined():
    raw = pd.DataFrame([*[offer(100)] * 20, offer(1000), offer(100, route="B -> A")])
    results = detect_price_anomalies(raw)
    groups = anomaly_group_summary(results)

    assert results.iloc[:21]["anomaly_status"].eq("zero_iqr").all()
    assert results.iloc[21]["anomaly_status"] == "insufficient_group_size"
    assert results[["anomaly_score", "lower_price_fence", "upper_price_fence"]].isna().all().all()
    assert groups["flag_rate_pct"].isna().all()


def test_expensive_offer_can_be_typical_in_its_own_route_cabin():
    raw = pd.DataFrame([
        *[offer(price) for price in [8, 9, 10, 11] * 5], offer(100, id="cheap-context"),
        *[offer(price, route="B -> A") for price in [80, 90, 100, 110] * 5],
        offer(100, route="B -> A", id="reverse-route"),
        *[offer(price, cabin_normalized="Business") for price in [80, 90, 100, 110] * 5],
        offer(100, cabin_normalized="Business", id="business"),
    ])
    results = detect_price_anomalies(raw)
    cases = results.loc[results["id"].ne("0007")]

    assert cases["anomaly_status"].tolist() == [HIGH, "within_fences", "within_fences"]
    assert cases["group_observation_count"].tolist() == [21, 21, 21]
    assert cases["group_median_price"].tolist() == [10, 100, 100]
    assert cases["median_gap_pct"].tolist() == [900, 0, 0]

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from src.price_gaps import screen_price_gaps


def offer(record_id: int, minute: float = 0, **changes: object) -> dict[str, object]:
    return {
        "id": record_id,
        "flight_key": ("01", "007", "2026-11-18", "THR", "BUZ", "15:00"),
        "route": "THR -> BUZ",
        "Airline_Code": "01",
        "flight_Num": "007",
        "cabin_normalized": "Economy",
        "departure_at": pd.Timestamp("2026-11-18 15:00"),
        "Agancy": "agency-a",
        "price": 100,
        "crawled_at": pd.Timestamp("2026-11-18 12:00") + pd.Timedelta(minutes=minute),
        "has_complete_flight_key": True,
        "has_valid_price": True,
        "lead_time_hours": 3,
        **changes,
    }


def test_symmetric_matching_includes_window_boundary_and_excludes_other_groups():
    raw = pd.DataFrame([
        offer(1, price=130), offer(2, 60, Agancy="agency-b"),
        offer(3, 60.5, Agancy="agency-b", price=50),
        offer(4, Agancy="agency-b", flight_key=("other-flight",), price=40),
        offer(5, Agancy="agency-b", cabin_normalized="Business", price=30),
        offer(6, -1, price=20),
    ])

    results = screen_price_gaps(raw).set_index("id")

    assert results.loc[[1, 2], "reference_id"].tolist() == [2, 1]
    assert results.loc[[1, 2], "crawl_gap_minutes"].tolist() == [60, 60]
    assert results.loc[[1, 2], "screening_status"].tolist() == ["flagged", "below_threshold"]
    assert results.loc[[1, 2], "relative_gap_pct"].tolist() == pytest.approx([30, -3000 / 130])
    assert results.loc[[1, 2], "absolute_price_gap"].tolist() == [30, 30]
    assert results.loc[[3, 4, 5, 6], "screening_status"].eq("unmatched").all()
    assert results.loc[[3, 4, 5, 6], "reference_id"].isna().all()
    assert results["comparable_offer_count"].sum() // 2 == 1


def test_uses_unrounded_gap_boundary_and_preserves_zero_gaps():
    raw = pd.DataFrame([
        offer(1, price=0.13), offer(2, price=0.12999999999999998), offer(3, price=0.10),
        offer(4, price=0.10, Agancy="agency-b"),
    ])

    results = screen_price_gaps(raw).set_index("id")

    assert results.loc[[1, 2, 3], "screening_status"].tolist() == [
        "flagged", "below_threshold", "below_threshold",
    ]
    assert results.loc[[3, 4], "relative_gap_pct"].tolist() == [0, 0]


def test_ineligible_offerings_cannot_serve_as_references():
    raw = pd.DataFrame([
        offer(1),
        offer(2, Agancy="agency-b", price=0, has_valid_price=False),
        offer(3, Agancy="agency-b", has_complete_flight_key=False),
        offer(4, Agancy="agency-b", lead_time_hours=0),
        offer(5, Agancy="agency-b", lead_time_hours=-1),
        offer(6, Agancy="agency-b", lead_time_hours=float("inf")),
        offer(7, Agancy="agency-b", lead_time_hours=None),
        offer(8, Agancy="agency-b", crawled_at=pd.NaT),
        offer(9, Agancy="  "),
        offer(10, Agancy=None),
        offer(11, Agancy="agency-b", cabin_normalized="  "),
        offer(12, Agancy="agency-b", cabin_normalized=None),
    ])

    results = screen_price_gaps(raw)

    assert results["screening_status"].tolist() == ["unmatched"] + ["ineligible"] * 11
    assert results[["reference_id", "reference_price", "reference_crawled_at", "relative_gap_pct"]].isna().all().all()
    assert results["comparable_offer_count"].eq(0).all()


def test_reference_selection_uses_price_then_time_then_id_and_preserves_input():
    raw = pd.DataFrame([
        offer(20, price=200), offer(21, 1, Agancy="agency-b", price=60),
        offer(1, 20, Agancy="agency-b", price=50), offer(10, 5, Agancy="agency-b", price=50),
        offer(2, -5, Agancy="agency-b", price=50), offer(22, price=1),
    ], index=[4, 2, 4, 1, 6, 9])
    original = raw.copy()

    results = screen_price_gaps(raw)

    assert_frame_equal(raw, original)
    assert results.index.equals(raw.index)
    assert results["id"].tolist() == raw["id"].tolist()
    candidate = results.iloc[0]
    assert candidate["comparable_offer_count"] == 4
    assert candidate["reference_id"] == 2
    assert candidate["reference_price"] == 50
    assert candidate["crawl_gap_minutes"] == 5

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from src.price_trends import (
    composition_summary, eligible_offerings, normalized_price_summary, price_summary, select_routes,
)


def test_eligibility_preserves_input_and_applies_exact_boundaries():
    hours = [-1, 0, np.nan, np.inf, -np.inf, 1, 5.99, 6, 12, 24, 48, 72, 120, 121]
    raw = pd.DataFrame({
        "lead_time_hours": hours,
        "has_valid_price": [True] * 13 + [False],
        "price": [110] * 13 + ["invalid"],
        "has_complete_flight_key": [True] * 5 + [False] + [True] * 8,
    })
    original = raw.copy()

    eligible = eligible_offerings(raw)

    assert_frame_equal(raw, original)
    assert eligible.index.tolist() == list(range(5, 13))
    assert not eligible.at[5, "has_complete_flight_key"]
    assert eligible["lead_time_interval"].tolist() == [
        "0–6h", "0–6h", "6–12h", "12–24h", "24–48h", "48–72h", "72–120h", "120h+",
    ]
    assert eligible["lead_time_interval"].cat.ordered


def test_price_statistics_use_linear_quartiles_and_preserve_empty_intervals():
    eligible = eligible_offerings(pd.DataFrame({
        "lead_time_hours": [1, 2, 3, 4], "has_valid_price": True, "price": [10, 20, 40, 1000],
    }))

    market = price_summary(eligible)

    assert market.loc["0–6h"].to_dict() == {
        "observation_count": 4, "median_price": 30, "q1_price": 17.5, "q3_price": 280, "iqr_price": 262.5,
    }
    assert len(market) == 7
    assert market.loc["6–12h", "observation_count"] == 0
    assert market.drop(columns="observation_count").loc["6–12h"].isna().all()


def test_directed_routes_rank_by_count_then_label_and_have_all_intervals():
    eligible = eligible_offerings(pd.DataFrame({
        "lead_time_hours": [1] * 8, "has_valid_price": True, "price": range(1, 9),
        "route": ["B -> A", "B -> A", "B -> A", "Z -> Y", "A -> B", "C -> D", "A -> B", "C -> D"],
    }))

    selected = select_routes(eligible)
    routes = price_summary(eligible, selected.index)

    assert selected.to_dict() == {"B -> A": 3, "A -> B": 2, "C -> D": 2}
    assert routes.index.get_level_values("route").unique().tolist() == list(selected.index)
    assert len(routes) == 21
    assert routes.loc[("A -> B", "0–6h"), "observation_count"] == 2
    assert routes.loc[("A -> B", "120h+"), "observation_count"] == 0


def test_normalization_uses_full_group_median_and_excludes_sparse_groups():
    population = {
        "qualified": [(1, 100)] * 10 + [(6, 300)] * 10,
        "too small": [(1, 50)] * 10 + [(6, 500)] * 9,
        "one interval": [(1, 1000)] * 20,
        " ": [(1, 700)] * 10 + [(6, 700)] * 10,
        None: [(1, 700)] * 10 + [(6, 700)] * 10,
    }
    eligible = eligible_offerings(pd.DataFrame([
        {"route": "A -> B", "cabin_normalized": "Economy", "Agancy": agency,
         "lead_time_hours": hours, "price": price, "has_valid_price": True}
        for agency, observations in population.items() for hours, price in observations
    ]))

    summary, groups = normalized_price_summary(eligible)

    assert groups == 1
    assert summary["observation_count"].sum() == 20
    assert summary.loc["0–6h", "represented_group_count"] == 1
    assert summary.loc["0–6h", "median_index"] == .5
    assert summary.loc["6–12h", "median_index"] == 1.5
    assert summary.loc["6–12h", "q1_index"] == summary.loc["6–12h", "q3_index"] == 1.5
    assert summary.loc["6–12h", "restricted_median_price"] == 300
    assert summary.loc["0–6h", "coverage_pct"] == pytest.approx(100 / 6)
    assert summary.loc["12–24h", "observation_count"] == 0
    assert pd.isna(summary.loc["12–24h", "median_index"])


def test_composition_uses_all_eligible_observations_in_each_interval():
    eligible = eligible_offerings(pd.DataFrame({
        "lead_time_hours": [1, 2, 3, 6], "has_valid_price": True, "price": 100,
        "route": ["A -> B", "A -> B", "B -> A", "B -> A"],
        "cabin_normalized": ["Economy", "Business", "Economy", "Economy"],
        "Agancy": ["a", "a", None, "b"],
    }))

    composition = composition_summary(eligible)
    totals = composition.groupby(["lead_time_interval", "dimension"], observed=True)

    assert totals["percentage"].sum().tolist() == pytest.approx([100] * 6)
    first_agency = composition.loc[composition["lead_time_interval"].eq("0–6h") & composition["dimension"].eq("Agancy")]
    assert first_agency["eligible_count"].tolist() == [3, 3]
    assert first_agency.loc[first_agency["value"].eq("a"), "percentage"].item() == pytest.approx(200 / 3)
    assert first_agency.loc[first_agency["value"].isna(), "observation_count"].item() == 1

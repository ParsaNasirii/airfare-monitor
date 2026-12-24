from datetime import date
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest


APP = Path(__file__).resolve().parents[1] / "app.py"


def test_dashboard_filters_and_fixed_references(monkeypatch):
    monkeypatch.setattr("sys.argv", [str(APP)])
    page = AppTest.from_file(str(APP), default_timeout=45).run()

    def values():
        assert not page.exception
        return [metric.value for metric in page.metric]

    assert any("Synthetic demo" in item.value for item in page.caption)
    assert values()[:6] == ["1,050", "25", "5", "6.80", "3", "3"]
    assert len(page.get("plotly_chart")) == 6
    assert page.metric[3].label == "Median price (million toman)"
    assert len(page.date_input) == 2 and len(page.multiselect) == 4

    page.multiselect(key="agencies").set_value(["Birch"])
    page.multiselect(key="airlines").set_value(["AX"])
    page.multiselect(key="routes").set_value(["THR -> MHD"])
    page.multiselect(key="cabins").set_value(["Economy"])
    flight_day = date(2026, 5, 14)
    page.date_input(key="flight_date_range").set_value((flight_day, flight_day)).run()
    assert values()[0] == "7"
    gap = page.dataframe[0].value.set_index("Record ID").loc["D0185"]
    assert (gap["Ref. ID"], gap["Ref. agency"], gap["Ref. price"]) == ("D0184", "Atlas", 6.0)
    anomaly = page.dataframe[1].value.set_index("Record ID").loc["D0185"]
    assert (anomaly["Offered price"], anomaly["Group size"], anomaly["Group median"]) == (12.2, 147, 5.6)

    early = date(2026, 5, 4)
    page.date_input(key="crawl_date_range").set_value((early, early)).run()
    assert values()[:6] == ["0", "0", "0", "N/A", "0", "0"]
    assert values()[6:] == ["0", "0", "N/A", "N/A"] * 2
    assert page.info and not page.get("plotly_chart")

    page.button[0].click().run()
    assert values()[0] == "1,050" and not page.multiselect(key="agencies").value


def test_lead_chart_displays_isolated_quartiles_without_bridging_empty_bins():
    def page_script():
        import pandas as pd

        from app import lead_chart

        lead_chart(pd.DataFrame({
            "has_valid_price": [True] * 4,
            "lead_time_hours": [1, 5, 50, 60],
            "price": [10_000_000, 30_000_000, 40_000_000, 80_000_000],
        }))

    page = AppTest.from_function(page_script).run()
    assert not page.exception
    intervals, later_interval, medians = json.loads(page.get("plotly_chart")[0].proto.spec)["data"]
    assert (intervals["x"], intervals["y"]) == (["48–72h", "48–72h"], [5, 7])
    assert (later_interval["x"], later_interval["y"]) == (["0–6h", "0–6h"], [1.5, 2.5])
    assert medians["connectgaps"] is False
    assert len(medians["x"]) == 7

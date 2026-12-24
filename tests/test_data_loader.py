from datetime import datetime, time
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook

from src.data_loader import load_tickets
from src.preprocessing import prepare_data


HEADERS = [
    "flight_date", "dep_time", "arr_time", "flight_Num", "id", "crawled_at",
    "Agancy", "origin", "dest", "price", "cabin", "aircraft", "Airline_Code",
]


@pytest.fixture
def write_workbook(tmp_path):
    def write(headers=HEADERS, sheet_name="Tickets", rows=()):
        path = tmp_path / "sample.xlsx"
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = sheet_name
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
        workbook.save(path)
        return path

    return write


def test_load_tickets_preserves_records_and_cell_values(write_workbook):
    flight_date = datetime(2026, 11, 2)
    crawl_time = datetime(2026, 11, 1, 18, 30)
    rows = [
        (flight_date, time(8), time(10), "007", "00042", crawl_time,
         "NA", "THR", "MHD", 1000, "N/A", None, "01"),
        (flight_date, time(8), time(10), None, 42, crawl_time,
         "Other", "MHD", "THR", 2000, "ECONOMY", "", 1),
        (flight_date, time(8), time(10), 123, 43, crawl_time,
         "Other", "MHD", "THR", 2000, "ECONOMY", "A320", 1),
    ]
    df = load_tickets(write_workbook(rows=rows))

    assert df.shape == (3, 13)
    assert df.columns.tolist() == HEADERS
    assert df["id"].tolist() == ["00042", 42, 43]
    assert df["flight_Num"].dropna().tolist() == ["007", 123]
    assert df["flight_Num"].isna().tolist() == [False, True, False]
    assert df["aircraft"].isna().tolist() == [True, True, False]
    assert df["Airline_Code"].tolist() == ["01", 1, 1]
    assert df["Agancy"].tolist() == ["NA", "Other", "Other"]
    assert df.at[0, "cabin"] == "N/A"
    assert df.at[0, "flight_date"] == pd.Timestamp(flight_date)
    assert df.at[0, "dep_time"] == time(8)
    assert df["price"].tolist() == [1000, 2000, 2000]


def test_load_tickets_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"Workbook not found.*absent\.xlsx"):
        load_tickets(tmp_path / "absent.xlsx")


def test_load_tickets_missing_columns(write_workbook):
    with pytest.raises(ValueError, match=r"Missing required columns.*Airline_Code"):
        load_tickets(write_workbook(headers=HEADERS[:-1]))


def test_load_tickets_missing_worksheet(write_workbook):
    with pytest.raises(ValueError, match=r"Missing worksheet 'Tickets'"):
        load_tickets(write_workbook(sheet_name="Other"))


def test_load_tickets_reports_and_preserves_unexpected_columns(write_workbook):
    with pytest.warns(UserWarning, match=r"Unexpected columns.*note"):
        df = load_tickets(write_workbook(headers=[*HEADERS, "note"]))
    assert df.columns.tolist() == [*HEADERS, "note"]


def test_sample_workbook_matches_the_dashboard_demo():
    path = Path(__file__).resolve().parents[1] / "data" / "synthetic-offers.xlsx"
    sample = prepare_data(load_tickets(path))
    demo = prepare_data(load_tickets())
    pd.testing.assert_frame_equal(sample, demo, check_dtype=False, check_exact=True)


def test_demo_round_trips_through_tickets_worksheet(tmp_path):
    demo = load_tickets()
    assert demo.columns.tolist() == HEADERS
    assert demo["id"].is_unique and demo["id"].notna().all()

    path = tmp_path / "demo.xlsx"
    demo.to_excel(path, sheet_name="Tickets", index=False)
    loaded = load_tickets(path)
    assert loaded["id"].tolist() == demo["id"].tolist()
    assert loaded["price"].tolist() == demo["price"].tolist()
    assert loaded["crawled_at"].tolist() == demo["crawled_at"].tolist()

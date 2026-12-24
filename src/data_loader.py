import argparse
from pathlib import Path
from warnings import warn

import pandas as pd

from src.demo import demo_tickets


SHEET_NAME = "Tickets"
REQUIRED_COLUMNS = (
    "flight_date", "dep_time", "arr_time", "flight_Num", "id", "crawled_at",
    "Agancy", "origin", "dest", "price", "cabin", "aircraft", "Airline_Code",
)


def input_path() -> Path | None:
    parser = argparse.ArgumentParser(description="Explore observed airfare listings.")
    parser.add_argument("--input", type=Path, help="Excel workbook with a Tickets sheet (default: synthetic demo)")
    return parser.parse_args().input


def load_tickets(path: str | Path | None = None) -> pd.DataFrame:
    if path is None:
        return demo_tickets()

    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Workbook not found: {path}")

    with pd.ExcelFile(path, engine="openpyxl") as workbook:
        if SHEET_NAME not in workbook.sheet_names:
            raise ValueError(f"Missing worksheet {SHEET_NAME!r} in {path}")

        headers = next(workbook.book[SHEET_NAME].values, ())
        missing = [column for column in REQUIRED_COLUMNS if column not in headers]
        if missing:
            raise ValueError(f"Missing required columns in {SHEET_NAME!r}: {', '.join(missing)}")
        if None in headers or "" in headers or len(set(headers)) != len(headers):
            raise ValueError(f"Blank or duplicate column names in {SHEET_NAME!r}")

        unexpected = [column for column in headers if column not in REQUIRED_COLUMNS]
        if unexpected:
            warn(f"Unexpected columns in {SHEET_NAME!r}: {unexpected}", stacklevel=2)
        if tuple(column for column in headers if column in REQUIRED_COLUMNS) != REQUIRED_COLUMNS:
            warn(f"Required columns in {SHEET_NAME!r} are out of the expected order", stacklevel=2)

        return pd.read_excel(
            workbook,
            sheet_name=SHEET_NAME,
            dtype={"id": object, "flight_Num": object, "Airline_Code": object},
            keep_default_na=False,
            na_values=[""],
        )

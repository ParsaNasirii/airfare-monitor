# Airfare Monitor

Airfare Monitor compares prices quoted by different agencies for the same flight and tracks how listed fares vary with time to departure. The Streamlit dashboard and the command-line tool share the same [pandas analysis](src/).

![Airfare Monitor dashboard with route and date filters, market statistics and charts of flight schedules and prices](docs/images/overview.png)

The demo uses 1,050 synthetic listings across 25 flight schedules. In 37 of the 65 flagged comparisons, the reference fare was unusually low while the higher fare fell within the expected range for its route and cabin. The [analysis report](docs/analysis.md) examines two examples and shows how the results change under different thresholds.

## Quick start

From the repository root, create a Python 3.12 environment and start the dashboard.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

<details>
<summary>Windows PowerShell</summary>

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

</details>

## Data and exports

The dashboard and batch script use the built-in demo by default. To use your own data, copy the [sample workbook](data/synthetic-offers.xlsx) to `data/offers.xlsx` and replace the rows on the `Tickets` sheet. The [project brief](docs/problem-statement.md#workbook-fields) describes the required fields and formats.

```bash
python -m streamlit run app.py -- --input data/offers.xlsx
python run_analysis.py --input data/offers.xlsx
```

Run `python run_analysis.py` to export the demo results. Each batch run writes 11 CSV tables and five standalone Plotly charts to `outputs/`, replacing previous exports with the same names.

## Method

Each row records an advertised offer. Sales and seat availability are unknown. Prices are in Iranian rials and the dashboard displays millions of toman. The analysis assumes that observation and departure times share a time zone. Both price checks and the lead-time analysis require a positive, finite price observed before departure.

- **[Agency comparison](src/price_gaps.py)** flags an offer at least 30% above the lowest quote from another agency for the same schedule and cabin within 60 minutes.
- **[Outlier detection](src/anomalies.py)** applies the 1.5 × IQR rule to log prices within each directed route and cabin. Groups need at least 20 listings and a positive interquartile range.
- **[Lead time](src/price_trends.py)** compares medians and quartiles across seven intervals. The normalized series divides prices by the median for each route, cabin and agency, using groups with at least 20 listings across two or more intervals.

Dashboard filters preserve the original comparison prices and statistical limits. Flags identify offers for further review. Establishing a regulatory violation requires additional evidence.

## Tests

```bash
python -m pytest -q
```

# Airfare Monitor

Compare airfare listings across agencies, explore prices by time to departure, and flag unusually high or low offers for review.

The **Streamlit dashboard** and **Python command-line tool** share the same pandas analysis. Both run on a [synthetic dataset](src/demo.py) by default. You can also supply a local Excel workbook.

## Try the demo

From the repository root, use Python 3.12 and a virtual environment.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows PowerShell, create the environment with `py -3.12 -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1`.

### Follow one offer through both checks

The demo contains 1,050 fictional listings across five directed routes. Filter **Agency** to `Birch`, **Directed Route** to `THR -> MHD`, and **Cabin** to `Economy`. Find record **D0185** in the two review tables.

| Question | Reference for D0185 | What the dashboard shows |
| --- | --- | --- |
| What did another agency quote for the same flight? | Atlas listed D0184 ten minutes later at 6.0 million toman. | Birch quoted 12.2 million toman, a 103.33% gap. |
| Is the price unusual for this route and cabin? | The median across 147 economy listings was 5.6 million toman. | The offer exceeds the upper statistical fence. |

The charts reflect your filters. The review tables keep the original comparison prices and group statistics, so the Atlas reference stays visible even when you select only Birch.

## Run the analysis offline

```bash
python run_analysis.py
```

The command writes 11 CSV tables and five standalone Plotly charts to `outputs/`. Open the HTML files in a browser. Each run replaces the previous files with the same names.

| Explore | Start with |
| --- | --- |
| Missing values and price percentiles | `column_profile.csv`, `price_statistics.csv` |
| Matched listings and sensitivity to time windows and price thresholds | `price_gap_candidates.csv`, `price_gap_sensitivity.csv` |
| Market, route and normalized prices by lead time | `market_price_trend.html`, `route_price_trends.html`, `normalized_price_trend.html` |
| Outlier scores and individual listings within their groups | `anomaly_scores.html`, `anomaly_examples.html` |

## Use your own data

Pass the path to a local `.xlsx` file. Streamlit needs the extra `--` before the application arguments.

```bash
python -m streamlit run app.py -- --input data/offers.xlsx
python run_analysis.py --input data/offers.xlsx
```

The `Tickets` sheet must contain these headers. Keep the spelling of `Agancy` for compatibility with the [workbook reader](src/data_loader.py).

```text
flight_date, dep_time, arr_time, flight_Num, id, crawled_at, Agancy, origin, dest, price, cabin, aircraft, Airline_Code
```

Use a unique, nonempty `id` per observation. Store prices as numbers in Iranian rials (IRR). The dashboard displays millions of toman, with 10,000,000 IRR per displayed unit. Use Excel dates and times or ISO-formatted strings without time zones. All timestamps must share a common clock.

The input workbook stays unchanged. Keep your workbooks and exports local. The repository ignores `data/`, `outputs/` and Excel files.

## How to interpret the results

Each row represents an observed offer. Listings alone cannot tell us how many tickets sold, how many seats were available, or whether a flight departed. Both screening methods flag records for review. A flag alone cannot establish a regulatory violation.

- **[Schedule matching](src/preprocessing.py)** uses airline, flight number, flight date, origin, destination and departure time. The dashboard counts distinct complete schedules. A return trip is a separate route.
- **[Agency comparison](src/price_gaps.py)** finds the lowest offer from a different agency for the same schedule and cabin within 60 minutes in either direction. A gap of at least 30% triggers a flag. Fare conditions may differ.
- **[Contextual anomalies](src/anomalies.py)** use the natural log of prices within each directed route and cabin. Groups need at least 20 eligible observations and a positive interquartile range (IQR). Prices outside the quartiles by more than 1.5 IQRs are flagged. A very small IQR can amplify scores.
- **[Lead-time trends](src/price_trends.py)** compare medians and quartiles across seven intervals. The normalized index divides each price by its route, cabin and agency group's median, using groups with at least 20 observations across two or more intervals. Changes in the mix of listings can affect the trend.

Both screening methods and the lead-time analysis require a positive, finite price and an observation strictly before departure. The dashboard reports flag rates among assessable observations and shows coverage separately.

## Tests

```bash
python -m pytest -q
```

The [test suite](tests/) covers workbook parsing, data preparation, matching boundaries, outlier detection, lead-time calculations and dashboard filters.

## Author

[Parsa Nasiri](https://github.com/ParsaNasirii)

# Airfare Monitor

**When one agency quotes twice as much as another, which offer deserves a closer look?**

Airfare Monitor compares listings for the same flight, checks each price against its route and cabin, and shows how offers vary with time to departure. Explore the results in Streamlit or export the analysis as CSV tables and interactive Plotly charts.

[Try the demo](#quick-start) · [Read the findings](reports/demo-analysis.md) · [Download the sample workbook](https://raw.githubusercontent.com/ParsaNasirii/airfare-monitor/main/data/synthetic-offers.xlsx) · [Explore the project brief](docs/problem-statement.md)

![Streamlit dashboard showing date and route filters, six market metrics, observed schedules by route and the number of distinct prices per flight and cabin](screenshots/overview.png)

*The demo runs locally with 1,050 synthetic listings across 25 schedules, five directed routes, three agencies and two cabins. Each row represents an advertised offer. Sales and seat availability are unknown.*

## One route, two very different explanations

On two departures from Tehran to Mashhad, Birch quoted about 103% more than Atlas. On the first departure, Birch’s price was unusually high. On the second, Atlas’s price was unusually low.

![On 14 May the Birch price of 12.20 million toman is unusually high. On 16 May the Atlas price of 2.95 million is unusually low.](docs/price-comparison.svg)

Across the demo, **37 of 65** offers flagged for a large price gap fell inside the statistical limits for their route and cabin. In all 37 cases, the cheapest comparison offer was unusually low. Reviewing both sides of a match helps explain why a listing was flagged.

[See the full breakdown, sensitivity checks and limitations →](reports/demo-analysis.md)

## Quick start

Use **Python 3.12**. The demo works without an API key or a separate dataset.

```bash
git clone https://github.com/ParsaNasirii/airfare-monitor.git
cd airfare-monitor
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

<details>
<summary>Windows PowerShell setup</summary>

After cloning the repository, run these commands from its root.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

</details>

## Walk through a price review

1. Open the local address printed by Streamlit. Leave both date ranges at their defaults.
2. Select **THR → MHD** under Directed Route, **Birch** under Agency and **Economy** under Cabin.
3. Scroll to **Price gaps and statistical anomalies**. The selection contains 49 offers. Compare records `D0185` and `D0266` in the first table with the records in the second.

![Filtered dashboard showing two agency price gaps and three statistical anomalies among 49 Birch economy listings](screenshots/review.png)

**Why is Atlas still visible?** Filters change the displayed offers and descriptive charts. The app computes matches and statistical limits before filtering, so the reference price stays available even when its agency is outside the selection.

## Explore prices by time to departure

Select **Reset Filters** to see all agencies. The dots on the left show agency medians. The bars and shaded band show the middle 50% of prices. The line on the right connects the median prices for seven time intervals.

![Agency price distributions beside a lead-time chart showing the median and quartiles for seven intervals before departure](screenshots/pricing.png)

The demo median moves from 6.20 million toman at least five days out to 8.50 million in the final six hours. The [generator](src/demo.py) builds in a late-booking premium. These figures illustrate the method and cannot establish when to buy a ticket.

## Run the analysis offline

From the activated environment, run either command. Both produce the same analytical results. The raw column profile records different pandas types for the flight date and three identifier columns when Excel supplies the input.

```bash
python run_analysis.py
python run_analysis.py --input data/synthetic-offers.xlsx
```

The command writes **11 CSV tables and five standalone HTML charts** to `outputs/`. Open the charts in a browser. Each run replaces files with the same names, so save any results you want to keep elsewhere.

| Question | Where to start in `outputs/` |
| --- | --- |
| Which fields are missing or inconsistent? | `column_profile.csv`, `price_statistics.csv` |
| Which offers exceed their reference price by at least 30%? | `price_gap_candidates.csv`, `price_gap_sensitivity.csv` |
| How do prices vary by lead time? | `market_price_trend.html`, `route_price_trends.html`, `normalized_price_trend.html` |
| How unusual is an offer within its group? | `anomaly_scores.html`, `anomaly_examples.html`, `anomaly_group_summary.csv` |

## Use your own workbook

Copy the [sample workbook](data/synthetic-offers.xlsx) to `data/offers.xlsx` and replace its example records. Keep the `Tickets` sheet and header row. The [input guide](docs/problem-statement.md#workbook-fields) covers all 13 fields, units and formats.

```bash
python -m streamlit run app.py -- --input data/offers.xlsx
python run_analysis.py --input data/offers.xlsx
```

The extra `--` passes the workbook path to the Streamlit app. Input files are read in memory and left unchanged. Only the synthetic example is tracked under `data/`. Keep private observations out of that file.

## How the analysis works

| Step | Rule | Implementation |
| --- | --- | --- |
| Identify schedules | Match airline, flight number, date, origin, destination and departure time. Count distinct complete schedules. | [Preparation](src/preprocessing.py) |
| Compare agencies | Find the lowest price from another agency for the same schedule and cabin within 60 minutes in either direction. Flag gaps of at least 30%. | [Price matching](src/price_gaps.py) |
| Detect unusual offers | Compare log prices within each directed route and cabin using 1.5 times the interquartile range. Require 20 or more eligible observations and a positive spread. | [Anomaly detection](src/anomalies.py) |
| Summarize lead time | Report medians and quartiles in seven intervals. Normalize each eligible price by its route, cabin and agency group's median. | [Price trends](src/price_trends.py) |
| Filter results | Recalculate descriptive metrics and keep the original price references for review. | [Dashboard metrics](src/metrics.py) |

Both price checks and the lead-time analysis require a positive, finite price and an observation strictly before departure. The normalized trend uses groups with at least 20 listings across two or more intervals. A flag is a prompt to examine fare terms, availability and timing. It cannot establish a regulatory violation.

## Development

[Streamlit](app.py) and the [batch command](run_analysis.py) share the same pandas functions in [src/](src/). The [pytest suite](tests/) checks the workbook against the built-in demo, exercises threshold boundaries and verifies dashboard filters and fixed references.

```bash
python -m pytest -q
```

Built by [Parsa Nasiri](https://github.com/ParsaNasirii) with Python, pandas, NumPy, Streamlit, Plotly and openpyxl.

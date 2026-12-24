# Airfare review findings

[Airfare Monitor](../README.md) / [Project brief](problem-statement.md) / [Synthetic workbook](../data/synthetic-offers.xlsx)

**Check the comparison price before escalating a large gap.** Of 65 offers flagged for a price gap, 37 fell inside the statistical limits for their route and cabin. For every one of those 37, the other agency's unusually low price explains why the gap was so large.

This report uses a deterministic simulation of May 2026 listings. It demonstrates how the checks behave under known conditions. The figures describe the sample only.

## Two offers with a 103% gap

![Two synthetic comparisons for THR to MHD economy. The high outlier on 14 May is Birch at 12.20. The low outlier on 16 May is Atlas at 2.95.](images/price-comparison.svg)

Both pairs cover economy listings for flight AX 100 from THR to MHD. Within each pair, the agencies were observed ten minutes apart. The full route and cabin group contains 147 observations with a median of **5.60 million toman**. Its lower and upper statistical limits are approximately **4.51** and **6.93**.

| Departure | Birch offer | Atlas reference | Relative gap | First record to check |
| --- | ---: | ---: | ---: | --- |
| 14 May | D0185 · 12.20 | D0184 · 6.00 | +103.33% | Birch D0185 exceeds the upper limit. |
| 16 May | D0266 · 6.00 | D0265 · 2.95 | +103.39% | Atlas D0265 falls below the lower limit. |

The gap is the difference between the offer and the reference, divided by the reference. On 16 May, a third agency, Cedar, offered the same flight and cabin for 6.10 million toman. That listing also triggered a gap against D0265. Looking up the common reference once can explain both alerts.

### Dashboard filters

[Start the dashboard](../README.md#quick-start) and leave both date ranges unchanged. Select **THR → MHD**, **Birch** and **Economy**. Of the 49 visible listings, two exceed the gap threshold. Only D0185 also exceeds the upper statistical limit.

![The filtered dashboard shows D0266 and D0185 in the price gap table and D0185, D0053 and D0212 in the anomaly table.](images/review.png)

Switch the agency to **Atlas** to find D0265 among the low outliers. The app computes matches and statistical limits before applying filters, so changing the selection preserves the original references.

## What the two checks catch

All 1,050 listings in the demo have valid prices, positive lead times, complete schedule keys and a match from another agency. All ten route and cabin groups have at least 20 eligible observations and nonzero log-price spread.

| Agency comparison | High outlier | Within limits | Low outlier | Total |
| --- | ---: | ---: | ---: | ---: |
| Gap of at least 30% | 28 | 37 | 0 | 65 |
| Below threshold | 0 | 966 | 19 | 985 |
| **Total** | **28** | **1,003** | **19** | **1,050** |

The agency comparison flagged **6.19%** of assessable listings. The statistical check flagged **4.48%**. The checks overlap on 28 records, so the combined review queue contains **84 distinct offers**. Adding the two flag counts would count those 28 twice.

The agency check compares the lowest other-agency quote within 60 minutes for the same schedule and cabin. The statistical check takes the natural log of each price, calculates the first and third quartiles in its route and cabin group, and extends the limits by 1.5 interquartile ranges on each side.

## Prices by time to departure

Select **Reset Filters** to restore the full sample. The dots on the left show agency medians. The bars and shaded band show the middle 50% of prices.

![Demo agency medians and interquartile ranges alongside a lead-time chart with seven intervals](images/pricing.png)

The median rises from 6.20 million toman in the earliest interval to 8.50 million in the latest, a **37.1%** difference. The pattern includes two dips. The median for 48–72 hours is lower than for 72–120 hours, and the same is true for 12–24 hours versus 24–48 hours.

| Hours before departure | Listings | Median, million toman | Middle 50%, million toman | Median price index |
| --- | ---: | ---: | ---: | ---: |
| 120 or more | 150 | 6.20 | 4.825–9.750 | 0.928 |
| 72–120 | 150 | 6.90 | 5.100–10.150 | 0.965 |
| 48–72 | 150 | 6.35 | 5.000–10.000 | 0.946 |
| 24–48 | 150 | 7.30 | 5.300–10.600 | 1.000 |
| 12–24 | 150 | 6.95 | 5.300–10.800 | 1.022 |
| 6–12 | 150 | 7.40 | 5.625–11.400 | 1.085 |
| Under 6 | 150 | 8.50 | 5.900–11.800 | 1.126 |

Each interval includes its lower bound and excludes its upper bound. Observations at or after departure are excluded.

The index divides each price by the median for its route, cabin and agency. An index of 1.00 means the price equals that group's median. All 30 groups contribute to every interval here. In an uneven sample, checking the coverage column in `normalized_price_trend.csv` helps identify which observations drop out.

The [simulation](../src/demo.py) adds a premium close to departure and doubles the usual base price for business class. The pooled median combines both cabins. It cannot tell us how an individual fare will change or whether waiting would save a buyer money.

## Sensitivity to the screening rules

| Change from the default | Flagged offers | Explanation |
| --- | ---: | --- |
| 60 minutes and a 30% gap | 65 | Baseline with 1,050 comparable pairs |
| Shorten the window to 15 minutes | 53 | The two outer agencies are observed 20 minutes apart. Removing their direct match leaves 700 pairs. |
| Widen the window to 120 minutes | 65 | No new comparable pairs enter. |
| Raise the required gap to 50% | 65 | All baseline flags still meet the higher threshold. |
| Raise the required gap to 100% | 38 | Only offers at least twice the reference price remain. |

Changing the statistical multiplier from 1.5 to 3.0 leaves the same 28 high and 19 low observations outside the limits. The generator periodically doubles or halves an offer, producing a clear separation. Stability on these examples gives no estimate of real-world precision or recall.

## Reproduce the counts

From the repository root in an activated environment, run the analysis on the workbook.

```bash
python run_analysis.py --input data/synthetic-offers.xlsx
```

The two candidate files share observation IDs. This check also looks up each reference in the low-outlier set.

```python
import pandas as pd

gaps = pd.read_csv("outputs/price_gap_candidates.csv")
outliers = pd.read_csv("outputs/anomaly_candidates.csv")
low_ids = outliers.loc[outliers["anomaly_status"] == "low_price_anomaly", "id"]
inside = gaps.loc[~gaps["id"].isin(outliers["id"])]

print(len(inside), inside["reference_id"].isin(low_ids).sum())
print(len(set(gaps["id"]) | set(outliers["id"])))
```

The first line prints `37 37`. The second prints `84`. The interval table uses `market_price_trend.csv` and `normalized_price_trend.csv`. The sensitivity results come from `price_gap_sensitivity.csv` and `anomaly_sensitivity.csv`.

## Before acting on an alert

Verify both prices, confirm that both offers were available and compare fare class, baggage, taxes and refund conditions. Repeated observations of one schedule may be correlated. The sample contains no sales or independently verified violations, so the flags support investigation only.

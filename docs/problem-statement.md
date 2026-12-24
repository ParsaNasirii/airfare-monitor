# Project brief

[Airfare Monitor](../README.md) / [Demo analysis](../reports/demo-analysis.md) / [Sample workbook](../data/synthetic-offers.xlsx)

## The decision

A pricing analyst sees two online agencies quote different prices for what appears to be the same flight. Checking every listing by hand is expensive. Which pairs deserve attention first, and what evidence would explain the difference?

The analyst needs to see each offer beside its cheapest comparable quote, the time between observations and the usual price range for that direction and cabin. A separate view should show how prices and the mix of listings vary as departure approaches.

## What counts as an observation?

An observation is one price displayed by one agency at one point in time. A schedule can appear many times. Counting its observations measures how often it was seen. Counting distinct schedules measures the breadth of the observed service. Neither count measures passengers, seats or sales.

The synthetic example follows 25 schedules. For each one, the [generator](../src/demo.py) creates two cabins, seven observation times per cabin and three agencies per time. It varies base fares by route and date, adds price differences across agencies and lead times, and introduces occasional high and low prices.

## Questions to answer

| Question | Evidence to inspect |
| --- | --- |
| How much of the observed supply can we identify? | Complete schedule keys, directed routes, missing identifiers and repeat observations |
| Which offers look expensive relative to another seller? | A matching flight and cabin, both record IDs, the price difference and the elapsed minutes |
| Which end of a price gap looks unusual? | The distribution of log prices for the same route and cabin, its size and its statistical limits |
| How does the mix of listings affect price comparisons? | Counts by agency, route and cabin in each lead-time interval, alongside the normalized trend |
| How sensitive is the review queue to the rules? | Coverage and flag counts as the time window, gap threshold or statistical multiplier changes |

## Workbook fields

Use an Excel workbook with a worksheet named `Tickets`. The [reader](../src/data_loader.py) expects the following headers in the first row, in this order. The examples below describe synthetic record `D0185`.

| Header | Example | Meaning |
| --- | --- | --- |
| `flight_date` | 2026-05-14 | Scheduled departure date |
| `dep_time` | 09:00 | Scheduled departure time |
| `arr_time` | 10:30 | Scheduled arrival time |
| `flight_Num` | 100 | Flight number. Store as text to preserve leading zeroes. |
| `id` | D0185 | Unique, nonempty observation identifier |
| `crawled_at` | 2026-05-13 23:50 | Date and time the offer was observed |
| `Agancy` | Birch | Agency label. Keep this spelling for compatibility. |
| `origin` | THR | Origin airport |
| `dest` | MHD | Destination airport |
| `price` | 122000000 | Numeric offered price in Iranian rials |
| `cabin` | Economy | Cabin label, such as Economy, Premium Economy or Business |
| `aircraft` | A320 | Aircraft type, if known |
| `Airline_Code` | AX | Airline identifier |

Use native Excel dates and times or ISO-formatted strings without timezone offsets. All timestamps must share a common clock. The dashboard divides rial prices by 10,000,000 to show **millions of toman**. Exported price columns retain the input units.

## Review criteria

- The market view counts complete schedules once, even when several agencies list them repeatedly.
- A comparison must retain its reference ID and price when a filter hides the other agency.
- Coverage and flag rates use separate denominators. An offer without a valid comparison stays unassessed.
- Anyone can reproduce the [worked example](../reports/demo-analysis.md) using the supplied workbook or built-in demo.

The data contain no fare rules, baggage allowance, inventory confirmation or completed transactions. A reviewer would need additional evidence before attributing a price difference to an agency's conduct.

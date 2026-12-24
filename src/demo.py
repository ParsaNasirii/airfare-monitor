from datetime import datetime, timedelta

import pandas as pd


def demo_tickets() -> pd.DataFrame:
    routes = [
        ("THR", "MHD", "AX", 48, 7),
        ("MHD", "THR", "BY", 45, 6),
        ("THR", "SYZ", "CZ", 39, 5),
        ("SYZ", "KIH", "AX", 32, 4),
        ("THR", "KIH", "BY", 56, 3),
    ]
    rows = []
    for index, (origin, dest, airline, base, days) in enumerate(routes):
        for day in range(days):
            departure = datetime(2026, 5, 10 + day, 9 + index * 2)
            for cabin, factor in [("Economy", 1), ("Business", 2)]:
                for hours, premium in [(144, 0), (96, 2), (60, 1), (36, 4), (18, 5), (9, 8), (3, 10)]:
                    for offset, agency in enumerate(["Atlas", "Birch", "Cedar"]):
                        record = len(rows) + 1
                        price = (base + day + premium + offset) * factor * 1_000_000
                        if record % 37 == 0:
                            price *= 2
                        elif record % 53 == 0:
                            price //= 2
                        rows.append({
                            "flight_date": departure.date(),
                            "dep_time": departure.time(),
                            "arr_time": (departure + timedelta(minutes=90)).time(),
                            "flight_Num": str(100 + index),
                            "id": f"D{record:04d}",
                            "crawled_at": departure - timedelta(hours=hours, minutes=offset * 10),
                            "Agancy": agency,
                            "origin": origin,
                            "dest": dest,
                            "price": price,
                            "cabin": cabin,
                            "aircraft": "A320",
                            "Airline_Code": airline,
                        })
    return pd.DataFrame(rows)

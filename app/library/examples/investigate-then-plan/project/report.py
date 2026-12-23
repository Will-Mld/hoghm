"""The daily report: how much money the shop made on each day. python report.py prints one line per day."""
import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent


def orders():
    with open(HERE / "orders.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def day_of(row):
    """The day of an order. The till writes the time in UTC."""
    return datetime.fromisoformat(row["time"]).date().isoformat()


def report():
    days = defaultdict(float)
    for row in orders():
        if row["state"] == "paid":
            days[day_of(row)] += float(row["amount"])
    return dict(sorted(days.items()))


if __name__ == "__main__":
    for d, s in report().items():
        print("%s;%.2f" % (d, s))

"""Create the original FinSight demo ledger with fictional vendors and values."""
import argparse
import csv
from datetime import date, timedelta
from pathlib import Path
from random import Random


def demo_rows():
    rng = Random(87021)
    start = date(2025, 1, 1)
    vendors = (
        ("Fictional Birch Office", "Supplies", "GL-0100", 80),
        ("Fictional North Loop Travel", "Travel", "GL-0210", 270),
        ("Fictional Lantern IT", "Technology", "GL-0300", 420),
        ("Fictional Blue Dune Facilities", "Facilities", "GL-0420", 610),
        ("Fictional Copper Freight", "Logistics", "GL-0550", 180),
    )
    rows = []
    for index in range(970):
        vendor, category, account, baseline = rng.choice(vendors)
        posted = start + timedelta(days=rng.randrange(365))
        value = rng.lognormvariate(0, 1.18) * baseline
        if index % 43 == 0:
            value = -value / 3
        rows.append((posted, vendor, f"Demo entry {index + 1}", f"{value:.2f}", account, category))
    rows.extend(rows[25:40])
    for index in range(15):
        vendor, category, account, _ = vendors[index % len(vendors)]
        posted = start + timedelta(days=rng.randrange(365))
        value = rng.choice((18000, 28000, 44000, 65000))
        rows.append((posted, vendor, "Demo exceptional payment", f"{value:.2f}", account, category))
    rng.shuffle(rows)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("sample_transactions.csv"))
    args = parser.parse_args()
    with args.output.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(("date", "vendor", "description", "amount", "account", "category"))
        writer.writerows(demo_rows())


if __name__ == "__main__":
    main()

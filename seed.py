"""
seed.py - Demo data for Magnolia Restaurant Supply (a made-up distributor).

Builds about three months of orders for 6 reps and 48 restaurant customers,
always ending on today's date, so the dashboard looks current whenever the
app is shown. A few customers are made to go quiet on purpose so the at-risk
list has something to show, and quotas are set so the team lands a little
under target with two reps clearly behind.

The app runs this automatically the first time it starts. To reset the demo
data at any time (for example right before recording):

    python seed.py
"""

import random
import sys
from datetime import date, timedelta

import config
import database
import logic

REPS = [
    ("Danielle Ortiz", "Birmingham", ["Birmingham", "Hoover", "Homewood"], 1.13),
    ("Marcus Bell", "Montgomery", ["Montgomery", "Prattville", "Wetumpka"], 1.04),
    ("Priya Shah", "Auburn-Opelika", ["Auburn", "Opelika"], 0.96),
    ("Jordan Reeves", "Columbus GA", ["Columbus", "Phenix City"], 0.93),
    ("Tyler Gaines", "Tuscaloosa", ["Tuscaloosa", "Northport"], 0.79),
    ("Keisha Monroe", "Dothan", ["Dothan", "Enterprise"], 0.71),
]

NAME_FIRST = [
    "Red Clay", "Iron Skillet", "Gulf Breeze", "Pecan Street", "Copper Pot", "Front Porch",
    "Southern Table", "Brick Oven", "Cypress", "Old Mill", "Rail Yard", "Lucky Dog",
    "Sweetgrass", "River Bend", "Cast Iron", "Blue Heron", "Golden Fork", "Lakeside",
    "Twin Oaks", "Main Street", "Corner Booth", "Smoke Ring", "Magnolia Lane", "Honeysuckle",
    "Pine Hill", "Dockside", "Saltwater", "Mockingbird", "Tin Roof", "Hickory Pit",
    "Green Tomato", "Silver Spoon", "Biscuit Barn", "Crawfish Hole", "Peach Orchard", "Lantern",
    "Black Kettle", "Southside", "Cornbread", "Hushpuppy", "Delta Moon", "Firefly",
    "Wishbone", "Rooster", "Ridgeline", "Union Station", "Bluebird", "Catfish Corner",
]
NAME_TYPE = ["Grill", "Kitchen", "BBQ", "Diner", "Cafe", "Taqueria", "Oyster Bar", "Pizzeria",
             "Bistro", "Tavern", "Deli", "Bakery", "Wings", "Fish Camp"]

PRODUCTS = {
    "Disposables": [("To-go clamshells, case of 200", 1.0), ("Nitrile gloves, case", 0.8),
                    ("Deli containers 32 oz, case", 0.7), ("Paper napkins, case", 0.5)],
    "Food & Beverage": [("Fryer oil, 35 lb jug", 1.2), ("Coffee beans, 5 lb", 0.6),
                        ("Sweet tea concentrate", 0.5), ("Pickle chips, 5 gal", 0.4)],
    "Janitorial": [("Degreaser concentrate, 4 gal", 0.7), ("Sanitizer tablets", 0.5),
                   ("Anti-fatigue floor mats", 0.9)],
    "Smallwares": [("Half sheet pans, 12 pack", 0.9), ("Hotel pans, 6 pack", 0.8),
                   ("Chef knife, 10 in", 0.4), ("Cutting boards, 6 pack", 0.6)],
    "Equipment": [("Countertop fryer", 2.6), ("Commercial blender", 1.8), ("Wire shelving unit", 2.2)],
}
CATEGORY_WEIGHTS = [("Disposables", 34), ("Food & Beverage", 30), ("Janitorial", 14),
                    ("Smallwares", 16), ("Equipment", 6)]

# Customers that go quiet on purpose: (rep index, customer slot)
QUIET = [(5, 0), (5, 3), (4, 1), (3, 2), (1, 5)]


def _fallback_holidays(year):
    """Rough federal holiday list so demo orders don't land on days the trucks are parked."""
    def nth_weekday(month, weekday, n):
        d = date(year, month, 1)
        while d.weekday() != weekday:
            d += timedelta(days=1)
        return d + timedelta(weeks=n - 1)

    def last_weekday(month, weekday):
        d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
        while d.weekday() != weekday:
            d -= timedelta(days=1)
        return d

    return {d.isoformat() for d in [
        date(year, 1, 1), nth_weekday(1, 0, 3), last_weekday(5, 0), date(year, 7, 4),
        nth_weekday(9, 0, 1), nth_weekday(11, 3, 4), date(year, 12, 25),
    ]}


def _first_part(name):
    return next(first for first in NAME_FIRST if name.startswith(first))


def _pick_category(rng):
    total = sum(w for _, w in CATEGORY_WEIGHTS)
    roll = rng.uniform(0, total)
    for name, weight in CATEGORY_WEIGHTS:
        roll -= weight
        if roll <= 0:
            return name
    return CATEGORY_WEIGHTS[0][0]


def _next_open_day(d, holidays):
    while d.weekday() >= 5 or d.isoformat() in holidays:
        d += timedelta(days=1)
    return d


def reset(conn):
    for table in ("sales", "customers", "reps", "ai_reports"):
        conn.execute(f"DELETE FROM {table}")
    conn.commit()


def seed(conn, today=None, rng_seed=11):
    today = today or date.today()
    rng = random.Random(rng_seed)
    holidays = set()
    for year in (today.year - 1, today.year):
        holidays |= _fallback_holidays(year)

    month_start = date(today.year, today.month, 1)
    start = (month_start - timedelta(days=62)).replace(day=1)

    names = [f"{a} {b}" for a in NAME_FIRST for b in NAME_TYPE]
    rng.shuffle(names)
    used = set()

    rep_ids = []
    for name, territory, _cities, _target in REPS:
        cur = conn.execute("INSERT INTO reps (name, territory, monthly_quota) VALUES (?, ?, ?)",
                           (name, territory, 50000))
        rep_ids.append(cur.lastrowid)

    rows = []
    for r_index, (rep_name, territory, cities, _target) in enumerate(REPS):
        for slot in range(8):
            cust_name = next(n for n in names if _first_part(n) not in used)
            used.add(_first_part(cust_name))
            city = rng.choice(cities)
            cust_id = conn.execute(
                "INSERT INTO customers (name, city, rep_id) VALUES (?, ?, ?)",
                (cust_name, city, rep_ids[r_index]),
            ).lastrowid

            cadence = rng.choice([6, 7, 7, 8, 9, 10, 12])
            avg_order = rng.uniform(1300, 3200)
            stop = today
            if (r_index, slot) in QUIET:
                stop = today - timedelta(days=int(cadence * 2.4) + 3)

            d = _next_open_day(start + timedelta(days=rng.randint(0, cadence - 1)), holidays)
            while d <= stop:
                lines = 1 if rng.random() < 0.55 else 2
                order_total = avg_order * rng.uniform(0.7, 1.3)
                for share in ([1.0] if lines == 1 else [0.6, 0.4]):
                    category = _pick_category(rng)
                    product, weight = rng.choice(PRODUCTS[category])
                    amount = round(order_total * share * (weight if category == "Equipment" else 1), 2)
                    rows.append((d.isoformat(), rep_ids[r_index], cust_id, product, category,
                                 max(25.0, amount), "seed", d.isoformat() + "T08:00:00"))
                d = _next_open_day(d + timedelta(days=cadence + rng.randint(-1, 1)), holidays)

    conn.executemany(
        "INSERT INTO sales (sale_date, rep_id, customer_id, product, category, amount, source, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    _set_quotas(conn, today, holidays, rep_ids)


def _set_quotas(conn, today, holidays, rep_ids):
    """
    Quota = the rep's average month over the last two full months, rounded to
    $500. Then this month's orders are nudged up or down so each rep's run rate
    lands on their target pace, which gives the demo a clear story.
    """
    first, _last = logic.month_bounds(today.year, today.month)
    prev_last = first - timedelta(days=1)
    two_back = (prev_last.replace(day=1) - timedelta(days=1)).replace(day=1)
    history = database.sales_between(conn, two_back.isoformat(), prev_last.isoformat())

    days = logic.selling_days(today.year, today.month, holidays)
    month_sales = database.sales_between(conn, first.isoformat(), today.isoformat())
    sold_today = any(s["sale_date"] == today.isoformat() for s in month_sales)
    elapsed = logic.elapsed_selling_days(days, today, sold_today)

    for rep_id, (_name, _t, _c, target) in zip(rep_ids, REPS):
        avg_month = sum(s["amount"] for s in history if s["rep_id"] == rep_id) / 2
        quota = max(5000, round(avg_month / 500) * 500)
        database.update_quota(conn, rep_id, quota)

        sold = sum(s["amount"] for s in month_sales if s["rep_id"] == rep_id)
        if elapsed and sold:
            wanted = target * quota * elapsed / len(days)
            factor = wanted / sold
            conn.execute(
                "UPDATE sales SET amount = ROUND(amount * ?, 2) "
                "WHERE rep_id = ? AND sale_date BETWEEN ? AND ?",
                (factor, rep_id, first.isoformat(), today.isoformat()),
            )
    conn.commit()


def main():
    conn = database.connect()
    database.init_db(conn)
    reset(conn)
    seed(conn)
    print(f"Demo data loaded: {database.sales_count(conn)} sales into {config.DATABASE_PATH}")
    conn.close()


if __name__ == "__main__":
    sys.exit(main())

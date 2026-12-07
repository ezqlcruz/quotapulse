"""
logic.py - Business logic. Pure Python with no Flask and no SQL, so every rule
can be unit tested on its own (see tests/test_logic.py).

The questions a sales manager answers by hand every Monday:
  * How many selling days are in this month, and how many are used up?
  * At the current pace, where will each rep finish against quota?
  * What does each rep need per day from here to hit quota?
  * What commission has each rep earned (tiered: more above quota)?
  * Which customers have gone quiet compared to how often they usually order?
"""

import calendar
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

import config

ON_TRACK = "on-track"
WATCH = "watch"
BEHIND = "behind"


# ------------------------------------------------------------------ calendar

def month_bounds(year, month):
    last = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last)


def selling_days(year, month, holiday_dates):
    """Every Monday-Friday in the month that is not a public holiday."""
    first, last = month_bounds(year, month)
    days, d = [], first
    while d <= last:
        if d.weekday() < 5 and d.isoformat() not in holiday_dates:
            days.append(d)
        d += timedelta(days=1)
    return days


def elapsed_selling_days(days, today, sold_today=False):
    """
    Selling days already used up. Days before today always count. Today counts
    only once sales have been logged for it, so a Monday-morning forecast is not
    dragged down by a day that has barely started.
    """
    used = sum(1 for d in days if d < today)
    if today in days and sold_today:
        used += 1
    return used


def calendar_strip(year, month, holidays, today, sales_by_day):
    """One entry per calendar day for the selling-day strip on the dashboard."""
    names = {h["date"]: h["name"] for h in holidays}
    first, last = month_bounds(year, month)
    strip, d = [], first
    while d <= last:
        key = d.isoformat()
        if key in names and d.weekday() < 5:
            kind = "holiday"
        elif d.weekday() >= 5:
            kind = "weekend"
        elif d < today:
            kind = "done"
        elif d == today:
            kind = "today"
        else:
            kind = "ahead"
        strip.append({
            "day": d.day,
            "date": key,
            "weekday": "MTWTFSS"[d.weekday()],
            "kind": kind,
            "holiday": names.get(key),
            "sales": round(sales_by_day.get(key, 0.0), 2),
        })
        d += timedelta(days=1)
    return strip


# ------------------------------------------------------------------ pace and money

def forecast(sold, elapsed, total):
    """Straight-line run rate: average per selling day so far, times all selling days."""
    if total <= 0:
        return sold
    if elapsed <= 0 or elapsed >= total:
        return sold
    return sold / elapsed * total


def pace_status(forecast_pct):
    if forecast_pct >= 1.0:
        return ON_TRACK
    if forecast_pct >= 0.9:
        return WATCH
    return BEHIND


def commission(sold, quota, base_rate=None, above_rate=None):
    """Tiered plan: base rate on sales up to quota, a higher rate on every dollar above it."""
    base_rate = config.BASE_COMMISSION_RATE if base_rate is None else base_rate
    above_rate = config.ABOVE_QUOTA_RATE if above_rate is None else above_rate
    up_to_quota = min(sold, quota)
    above = max(0.0, sold - quota)
    return round(up_to_quota * base_rate + above * above_rate, 2)


def rep_scorecards(reps, month_sales, elapsed, total):
    """Build one scorecard per rep from this month's sales."""
    remaining = max(0, total - elapsed)
    sold_by_rep = defaultdict(float)
    orders_by_rep = defaultdict(int)
    for s in month_sales:
        sold_by_rep[s["rep_id"]] += s["amount"]
        orders_by_rep[s["rep_id"]] += 1

    cards = []
    for rep in reps:
        quota = rep["monthly_quota"]
        sold = round(sold_by_rep[rep["id"]], 2)
        projected = round(forecast(sold, elapsed, total), 2)
        projected_pct = projected / quota if quota else 0
        gap = max(0.0, quota - sold)
        cards.append({
            **rep,
            "sold": sold,
            "pct_to_quota": sold / quota if quota else 0,
            "forecast": projected,
            "forecast_pct": projected_pct,
            "status": pace_status(projected_pct),
            "gap": round(gap, 2),
            "needed_per_day": round(gap / remaining, 2) if remaining else (0.0 if gap == 0 else gap),
            "orders": orders_by_rep[rep["id"]],
            "avg_order": round(sold / orders_by_rep[rep["id"]], 2) if orders_by_rep[rep["id"]] else 0.0,
            "commission": commission(sold, quota),
            "projected_commission": commission(projected, quota),
        })
    cards.sort(key=lambda c: c["forecast_pct"], reverse=True)
    return cards


def team_summary(cards, elapsed, total):
    sold = sum(c["sold"] for c in cards)
    quota = sum(c["monthly_quota"] for c in cards)
    projected = sum(c["forecast"] for c in cards)
    remaining = max(0, total - elapsed)
    gap = max(0.0, quota - sold)
    return {
        "sold": round(sold, 2),
        "quota": round(quota, 2),
        "forecast": round(projected, 2),
        "forecast_pct": projected / quota if quota else 0,
        "pct_to_quota": sold / quota if quota else 0,
        "status": pace_status(projected / quota if quota else 0),
        "elapsed": elapsed,
        "total": total,
        "remaining": remaining,
        "needed_per_day": round(gap / remaining, 2) if remaining else 0.0,
        "behind": [c["name"] for c in cards if c["status"] == BEHIND],
        "commission": round(sum(c["commission"] for c in cards), 2),
    }


def pace_series(days, sales_by_day, quota, elapsed):
    """
    Data for the pace chart, one point per selling day:
      actual   - cumulative sales, only for the days already used
      target   - where the team needs to be to land exactly on quota
      forecast - the current run rate extended to month end
    """
    total = len(days)
    labels, actual, target, projected = [], [], [], []
    running = 0.0
    for i, d in enumerate(days, start=1):
        labels.append(f"{d:%b} {d.day}")
        target.append(round(quota * i / total, 2) if total else 0)
        if i <= elapsed:
            running += sales_by_day.get(d.isoformat(), 0.0)
            actual.append(round(running, 2))
        else:
            actual.append(None)
    daily_rate = running / elapsed if elapsed else 0.0
    for i in range(1, total + 1):
        projected.append(round(running + daily_rate * (i - elapsed), 2) if i >= elapsed and elapsed else None)
    return {"labels": labels, "actual": actual, "target": target, "forecast": projected}


# ------------------------------------------------------------------ accounts

def at_risk_accounts(history, today, multiplier=None, min_orders=3):
    """
    A customer is at risk when they have been quiet for longer than
    multiplier x their usual gap between orders. The usual gap is the median
    gap, so one long vacation in the history does not hide a real slowdown.
    """
    multiplier = config.AT_RISK_MULTIPLIER if multiplier is None else multiplier
    by_customer = defaultdict(list)
    for row in history:
        by_customer[row["customer_id"]].append(row)

    flagged = []
    for rows in by_customer.values():
        dates = sorted({date.fromisoformat(r["sale_date"]) for r in rows})
        if len(dates) < min_orders:
            continue
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        usual_gap = max(1.0, median(gaps))
        last_order = dates[-1]
        quiet = (today - last_order).days
        if quiet < 5 or quiet <= usual_gap * multiplier:
            continue
        total_spend = sum(r["amount"] for r in rows)
        avg_order = total_spend / len(rows)
        monthly_value = avg_order * (30 / usual_gap)     # what a normal month from them is worth
        first = rows[0]
        flagged.append({
            "customer_id": first["customer_id"],
            "customer": first["customer"],
            "city": first.get("city", ""),
            "rep_id": first["rep_id"],
            "rep_name": first["rep_name"],
            "last_order": last_order.isoformat(),
            "days_quiet": quiet,
            "usual_gap": round(usual_gap, 1),
            "overdue_ratio": round(quiet / usual_gap, 1),
            "avg_order": round(avg_order, 2),
            "monthly_value": round(monthly_value, 2),
            "orders": len(rows),
        })
    flagged.sort(key=lambda a: a["monthly_value"], reverse=True)
    return flagged


def top_products(month_sales, limit=5):
    totals = defaultdict(float)
    for s in month_sales:
        totals[s["product"]] += s["amount"]
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    best = ranked[0][1] if ranked else 1
    return [{"product": p, "amount": round(a, 2), "share": a / best} for p, a in ranked]


def category_mix(month_sales):
    totals = defaultdict(float)
    for s in month_sales:
        totals[s["category"]] += s["amount"]
    grand = sum(totals.values()) or 1
    return [{"category": c, "amount": round(a, 2), "pct": a / grand}
            for c, a in sorted(totals.items(), key=lambda kv: kv[1], reverse=True)]


def sales_by_day(month_sales):
    totals = defaultdict(float)
    for s in month_sales:
        totals[s["sale_date"]] += s["amount"]
    return dict(totals)

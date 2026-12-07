"""
validators.py - Server-side input validation.

The browser checks forms too (static/js/forms.js), but that check is only for
convenience: anyone can turn off JavaScript or send a request without a
browser. Every value is checked again here before it reaches the database.
Each function returns (clean_values, errors). An empty errors dict means OK.
"""

import re
from datetime import date, timedelta

CATEGORIES = ["Disposables", "Smallwares", "Janitorial", "Food & Beverage", "Equipment"]

MAX_SALE_AMOUNT = 50_000          # one order above this is almost certainly a typo
NAME_PATTERN = re.compile(r"^[A-Za-z0-9 &'.,#()/-]+$")
MONTH_PATTERN = re.compile(r"^(\d{4})-(\d{2})$")


def _text(value, label, errors, key, min_len=2, max_len=80):
    value = (value or "").strip()
    value = re.sub(r"\s+", " ", value)
    if len(value) < min_len:
        errors[key] = f"{label} needs at least {min_len} characters."
    elif len(value) > max_len:
        errors[key] = f"{label} can be at most {max_len} characters."
    elif not NAME_PATTERN.match(value):
        errors[key] = f"{label} can only use letters, numbers, spaces and & ' . , # ( ) / -"
    return value


def parse_amount(raw):
    """Accepts 1250, 1,250.50 or $1,250.50. Returns a float or None."""
    cleaned = (raw or "").strip().replace("$", "").replace(",", "")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", cleaned):
        return None
    return float(cleaned)


def parse_date(raw):
    try:
        return date.fromisoformat((raw or "").strip())
    except ValueError:
        return None


def validate_sale(form, rep_ids, today=None):
    today = today or date.today()
    errors, clean = {}, {}

    sale_date = parse_date(form.get("sale_date"))
    if sale_date is None:
        errors["sale_date"] = "Enter the sale date as YYYY-MM-DD."
    elif sale_date > today:
        errors["sale_date"] = "The sale date can't be in the future."
    elif sale_date < today - timedelta(days=365):
        errors["sale_date"] = "Sales older than one year can't be added."
    else:
        clean["sale_date"] = sale_date.isoformat()

    try:
        rep_id = int(form.get("rep_id", ""))
    except (TypeError, ValueError):
        rep_id = None
    if rep_id not in rep_ids:
        errors["rep_id"] = "Choose a sales rep from the list."
    else:
        clean["rep_id"] = rep_id

    clean["customer"] = _text(form.get("customer"), "Customer", errors, "customer")
    clean["product"] = _text(form.get("product"), "Product", errors, "product")

    category = (form.get("category") or "").strip()
    if category not in CATEGORIES:
        errors["category"] = "Choose a category from the list."
    clean["category"] = category

    amount = parse_amount(form.get("amount"))
    if amount is None:
        errors["amount"] = "Enter the amount as a number, like 1250 or 1250.50."
    elif amount <= 0:
        errors["amount"] = "The amount has to be more than $0."
    elif amount > MAX_SALE_AMOUNT:
        errors["amount"] = f"Orders over ${MAX_SALE_AMOUNT:,} are almost always a typo. Check the amount."
    else:
        clean["amount"] = round(amount, 2)

    return clean, errors


def validate_quota(raw):
    amount = parse_amount(raw)
    if amount is None:
        return None, "Enter the quota as a whole dollar amount, like 60000."
    if amount < 1_000 or amount > 5_000_000:
        return None, "Quota has to be between $1,000 and $5,000,000."
    return round(amount, 2), None


def parse_month(raw, today=None):
    """'2026-12' -> (2026, 12). Anything invalid falls back to the current month."""
    today = today or date.today()
    match = MONTH_PATTERN.match((raw or "").strip())
    if match:
        year, month = int(match.group(1)), int(match.group(2))
        if 2000 <= year <= 2100 and 1 <= month <= 12 and (year, month) <= (today.year, today.month):
            return year, month
    return today.year, today.month


def safe_next(target):
    """Only allow redirects to paths inside this app (blocks open-redirect tricks)."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return "/"

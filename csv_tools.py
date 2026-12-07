"""
csv_tools.py - File integration: import the weekly sales export, export reports.

Import is all-or-nothing: every row is validated first, and if any row is bad
nothing is saved and the manager gets a list of row numbers to fix. That way a
half-imported week can never throw off the forecast. Rows that are already in
the database (same date, rep, customer, product and amount) are skipped, so
uploading the same file twice does not double count sales.
"""

import csv
import io

import database
import validators

REQUIRED_COLUMNS = ["date", "rep", "customer", "product", "category", "amount"]
MAX_ROWS = 2000


class ImportResult:
    def __init__(self):
        self.imported = 0
        self.duplicates = 0
        self.errors = []          # list of (row_number, message)

    @property
    def ok(self):
        return not self.errors


def _is_duplicate(conn, sale):
    row = conn.execute(
        "SELECT 1 FROM sales s JOIN customers c ON c.id = s.customer_id "
        "WHERE s.sale_date = ? AND s.rep_id = ? AND c.name = ? AND s.product = ? AND s.amount = ?",
        (sale["sale_date"], sale["rep_id"], sale["customer"], sale["product"], sale["amount"]),
    ).fetchone()
    return row is not None


def import_sales(conn, raw_bytes, reps, today=None):
    result = ImportResult()

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        result.errors.append((0, "The file isn't plain text. Save it from Excel as CSV (UTF-8) and try again."))
        return result

    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_COLUMNS if c not in headers]
    if missing:
        result.errors.append((1, "Missing column(s): " + ", ".join(missing) +
                              ". The first row needs: " + ", ".join(REQUIRED_COLUMNS) + "."))
        return result
    reader.fieldnames = headers

    rep_ids = {r["id"] for r in reps}
    rep_by_name = {r["name"].lower(): r["id"] for r in reps}
    clean_rows = []

    for index, row in enumerate(reader, start=2):          # row 1 is the header
        if index - 1 > MAX_ROWS:
            result.errors.append((index, f"Files are limited to {MAX_ROWS} rows. Split it and upload in parts."))
            break
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue                                        # skip blank lines
        rep_name = (row.get("rep") or "").strip().lower()
        form = {
            "sale_date": row.get("date"),
            "rep_id": rep_by_name.get(rep_name, ""),
            "customer": row.get("customer"),
            "product": row.get("product"),
            "category": (row.get("category") or "").strip(),
            "amount": row.get("amount"),
        }
        sale, errors = validators.validate_sale(form, rep_ids, today=today)
        if "rep_id" in errors:
            errors["rep_id"] = f"Rep '{row.get('rep', '').strip()}' isn't on the team."
        for message in errors.values():
            result.errors.append((index, message))
        if not errors:
            clean_rows.append(sale)

    if result.errors:
        return result
    if not clean_rows:
        result.errors.append((0, "The file has a header but no sales rows."))
        return result

    try:
        for sale in clean_rows:
            if _is_duplicate(conn, sale):
                result.duplicates += 1
                continue
            database.add_sale(conn, sale, source="csv", commit=False)
            result.imported += 1
        conn.commit()                                        # one transaction for the whole file
    except Exception:
        conn.rollback()
        raise
    return result


def _safe(value):
    """Stop spreadsheet formula injection: a cell starting with = + - @ is run as a formula by Excel."""
    text = "" if value is None else str(value)
    if text and text[0] in "=+-@\t\r":
        return "'" + text
    return text


def build_csv(header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow([_safe(v) if isinstance(v, str) else v for v in row])
    return buffer.getvalue()


def sales_csv(sales):
    return build_csv(
        ["date", "rep", "customer", "product", "category", "amount"],
        [[s["sale_date"], s["rep_name"], s["customer"], s["product"], s["category"], f"{s['amount']:.2f}"]
         for s in sorted(sales, key=lambda s: (s["sale_date"], s["id"]))],
    )


def scorecard_csv(cards):
    return build_csv(
        ["rep", "territory", "quota", "sold", "pct_to_quota", "forecast", "forecast_pct",
         "status", "needed_per_day", "commission_earned"],
        [[c["name"], c["territory"], f"{c['monthly_quota']:.2f}", f"{c['sold']:.2f}",
          f"{c['pct_to_quota'] * 100:.1f}", f"{c['forecast']:.2f}", f"{c['forecast_pct'] * 100:.1f}",
          c["status"], f"{c['needed_per_day']:.2f}", f"{c['commission']:.2f}"] for c in cards],
    )

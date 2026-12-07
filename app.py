"""
app.py - Application tier. Flask routes that connect the pages (templates/)
to the business rules (logic.py), the data (database.py) and the outside
services (holidays_api.py, ai_client.py, csv_tools.py).

Every route follows the same pattern:
  1. read and validate the input        (validators.py)
  2. load what it needs from SQLite      (database.py)
  3. run the business rules              (logic.py)
  4. render a template or return JSON
"""

import logging
import secrets
import time
from datetime import date, timedelta
from functools import wraps

from flask import (Flask, Response, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)

import ai_client
import config
import csv_tools
import database
import holidays_api
import logic
import seed
import validators

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("quotapulse")

config.check_required()

app = Flask(__name__)
app.config.update(
    SECRET_KEY=config.SECRET_KEY,
    MAX_CONTENT_LENGTH=1 * 1024 * 1024,          # 1 MB cap on uploads and form posts
    SESSION_COOKIE_HTTPONLY=True,                # JavaScript can't read the session cookie
    SESSION_COOKIE_SAMESITE="Lax",               # other sites can't send it with their forms
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)
app.teardown_appcontext(database.close_db)

AI_COOLDOWN_SECONDS = 8
STATUS_LABELS = {logic.ON_TRACK: "On pace", logic.WATCH: "Close", logic.BEHIND: "Behind"}


# ------------------------------------------------------------------ startup

def setup():
    conn = database.connect()
    database.init_db(conn)
    database.ensure_admin(conn, config.ADMIN_USERNAME, config.ADMIN_PASSWORD)
    if not database.list_reps(conn):
        seed.seed(conn)
        log.info("Loaded demo data")
    conn.close()


setup()


# ------------------------------------------------------------------ template helpers

@app.template_filter("money")
def money(value, cents=False):
    return f"${value:,.2f}" if cents else f"${value:,.0f}"


@app.template_filter("pct")
def pct(value):
    return f"{value * 100:.0f}%"


@app.template_filter("nicedate")
def nicedate(value):
    d = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{d:%a %b} {d.day}"


@app.context_processor
def inject_globals():
    return {
        "company": config.COMPANY_NAME,
        "csrf_token": session.get("csrf_token", ""),
        "status_labels": STATUS_LABELS,
        "ai_on": ai_client.available(),
        "current_user": session.get("user"),
        "config_rates": (config.BASE_COMMISSION_RATE, config.ABOVE_QUOTA_RATE),
    }


# ------------------------------------------------------------------ security

@app.before_request
def protect():
    # A random CSRF token per session. Every form and fetch() must send it back.
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

    if request.method == "POST":
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        if not secrets.compare_digest(sent, session["csrf_token"]):
            abort(400, description="Your session expired. Reload the page and try again.")

    open_endpoints = {"login", "static"}
    if request.endpoint not in open_endpoints and not session.get("user"):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, error="Please sign in again."), 401
        return redirect(url_for("login", next=request.path))


@app.after_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


def login_required(view):
    """Explicit marker on every page (the before_request hook already enforces it)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user"):
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


# ------------------------------------------------------------------ the month view

def build_month(conn, year, month, refresh_holidays=False):
    """Everything the dashboard needs for one month, computed in one place."""
    today = date.today()
    first, last = logic.month_bounds(year, month)
    holidays = holidays_api.get_holidays(conn, year, refresh=refresh_holidays)
    days = logic.selling_days(year, month, holidays.dates)

    month_sales = database.sales_between(conn, first.isoformat(), last.isoformat())
    by_day = logic.sales_by_day(month_sales)

    if (year, month) < (today.year, today.month):
        elapsed = len(days)                                   # a finished month
    else:
        elapsed = logic.elapsed_selling_days(days, today, today.isoformat() in by_day)

    reps = database.list_reps(conn)
    cards = logic.rep_scorecards(reps, month_sales, elapsed, len(days))
    team = logic.team_summary(cards, elapsed, len(days))
    month_holidays = [h for h in holidays.holidays if h["date"].startswith(f"{year}-{month:02d}")]

    prev_month = first - timedelta(days=1)
    next_month = last + timedelta(days=1)
    return {
        "year": year,
        "month": month,
        "key": f"{year}-{month:02d}",
        "label": f"{first:%B %Y}",
        "short": f"{first:%B}",
        "is_current": (year, month) == (today.year, today.month),
        "prev_key": f"{prev_month.year}-{prev_month.month:02d}",
        "next_key": f"{next_month.year}-{next_month.month:02d}" if next_month <= today else None,
        "holidays": holidays,
        "month_holidays": month_holidays,
        "days": days,
        "sales": month_sales,
        "by_day": by_day,
        "cards": cards,
        "team": team,
        "strip": logic.calendar_strip(year, month, holidays.holidays, today, by_day),
        "top_products": logic.top_products(month_sales),
        "categories": logic.category_mix(month_sales),
    }


def at_risk(conn, rep_id=None):
    today = date.today()
    accounts = logic.at_risk_accounts(database.order_history(conn, today.isoformat()), today)
    return [a for a in accounts if rep_id is None or a["rep_id"] == rep_id]


# ------------------------------------------------------------------ sign in

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if session.get("lock_until", 0) > time.time():
            flash("Too many tries. Wait 30 seconds and sign in again.", "error")
            return render_template("login.html"), 429
        username = request.form.get("username", "").strip()[:60]
        password = request.form.get("password", "")[:200]
        if database.check_login(database.get_db(), username, password):
            token = session.get("csrf_token")
            session.clear()                                     # fresh session after sign-in
            session["csrf_token"] = token or secrets.token_urlsafe(32)
            session["user"] = username
            session.permanent = True
            return redirect(validators.safe_next(request.args.get("next")))
        session["fails"] = session.get("fails", 0) + 1
        if session["fails"] >= 5:
            session["lock_until"], session["fails"] = time.time() + 30, 0
        flash("That username and password don't match.", "error")
        return render_template("login.html"), 401
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Signed out.", "ok")
    return redirect(url_for("login"))


# ------------------------------------------------------------------ dashboard

@app.route("/")
@login_required
def dashboard():
    year, month = validators.parse_month(request.args.get("month"))
    conn = database.get_db()
    view = build_month(conn, year, month)
    accounts = at_risk(conn)
    summaries = database.recent_reports(conn, "summary", limit=1)
    return render_template("dashboard.html", view=view, accounts=accounts,
                           last_summary=summaries[0] if summaries else None)


@app.route("/api/pace")
@login_required
def api_pace():
    """JSON for the pace chart. dashboard.js fetches this from the browser."""
    year, month = validators.parse_month(request.args.get("month"))
    view = build_month(database.get_db(), year, month)
    series = logic.pace_series(view["days"], view["by_day"], view["team"]["quota"], view["team"]["elapsed"])
    return jsonify(ok=True, month=view["label"], **series)


@app.route("/holidays/refresh", methods=["POST"])
@login_required
def refresh_holidays():
    year, month = validators.parse_month(request.form.get("month"))
    result = holidays_api.get_holidays(database.get_db(), year, refresh=True)
    if result.status == "live":
        flash(f"Holiday calendar updated from Nager.Date: {len(result.holidays)} holidays in {year}.", "ok")
    elif result.status == "cached":
        flash("Couldn't reach the holiday service, so the saved calendar is still in use.", "error")
    else:
        flash("Couldn't reach the holiday service. Every weekday is counted as a selling day for now.", "error")
    return redirect(url_for("dashboard", month=f"{year}-{month:02d}"))


# ------------------------------------------------------------------ reps

@app.route("/reps/<int:rep_id>")
@login_required
def rep_detail(rep_id):
    conn = database.get_db()
    rep = database.get_rep(conn, rep_id)
    if rep is None:
        abort(404)
    year, month = validators.parse_month(request.args.get("month"))
    view = build_month(conn, year, month)
    card = next(c for c in view["cards"] if c["id"] == rep_id)
    rep_sales = [s for s in view["sales"] if s["rep_id"] == rep_id]
    notes = database.recent_reports(conn, "coaching", subject=rep["name"], limit=1)
    return render_template(
        "rep.html", view=view, rep=card, sales=rep_sales[:25], accounts=at_risk(conn, rep_id),
        top=logic.top_products(rep_sales, limit=4), last_note=notes[0] if notes else None,
        rank=[c["id"] for c in view["cards"]].index(rep_id) + 1,
    )


@app.route("/reps/<int:rep_id>/quota", methods=["POST"])
@login_required
def update_quota(rep_id):
    conn = database.get_db()
    rep = database.get_rep(conn, rep_id)
    if rep is None:
        abort(404)
    quota, error = validators.validate_quota(request.form.get("monthly_quota"))
    if error:
        flash(error, "error")
    else:
        database.update_quota(conn, rep_id, quota)
        flash(f"{rep['name']}'s monthly quota is now {money(quota)}.", "ok")
    return redirect(url_for("rep_detail", rep_id=rep_id))


# ------------------------------------------------------------------ sales

@app.route("/sales")
@login_required
def sales_list():
    year, month = validators.parse_month(request.args.get("month"))
    conn = database.get_db()
    first, last = logic.month_bounds(year, month)
    rep_id = request.args.get("rep", type=int)
    sales = database.sales_between(conn, first.isoformat(), last.isoformat(), rep_id=rep_id)
    return render_template("sales.html", sales=sales, reps=database.list_reps(conn),
                           rep_id=rep_id, month_key=f"{year}-{month:02d}", month_label=f"{first:%B %Y}",
                           total=sum(s["amount"] for s in sales))


def _sale_form(template_sale, sale_id=None):
    """Shared GET/POST handling for adding and editing a sale."""
    conn = database.get_db()
    reps = database.list_reps(conn)
    errors = {}
    form = template_sale
    if request.method == "POST":
        form = request.form.to_dict()
        clean, errors = validators.validate_sale(form, {r["id"] for r in reps})
        if not errors:
            if sale_id:
                database.update_sale(conn, sale_id, clean)
                flash(f"Sale updated: {clean['customer']}, {money(clean['amount'], cents=True)}.", "ok")
            else:
                database.add_sale(conn, clean)
                flash(f"Sale saved: {clean['customer']}, {money(clean['amount'], cents=True)}. "
                      "The forecast below already includes it.", "ok")
            return redirect(url_for("dashboard", month=clean["sale_date"][:7]))
        flash("Some fields need fixing before the sale can be saved.", "error")
    return render_template(
        "sale_form.html", form=form, errors=errors, reps=reps, sale_id=sale_id,
        categories=validators.CATEGORIES, today=date.today().isoformat(),
        min_date=(date.today() - timedelta(days=365)).isoformat(),
        customers=[c["name"] for c in database.list_customers(conn)],
    ), (400 if errors else 200)


@app.route("/sales/new", methods=["GET", "POST"])
@login_required
def new_sale():
    return _sale_form({"sale_date": date.today().isoformat()})


@app.route("/sales/<int:sale_id>/edit", methods=["GET", "POST"])
@login_required
def edit_sale(sale_id):
    sale = database.get_sale(database.get_db(), sale_id)
    if sale is None:
        abort(404)
    return _sale_form(sale, sale_id=sale_id)


# ------------------------------------------------------------------ CSV import / export

@app.route("/import", methods=["GET", "POST"])
@login_required
def import_csv():
    result = None
    if request.method == "POST":
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            flash("Choose a CSV file to upload.", "error")
        elif not upload.filename.lower().endswith(".csv"):
            flash("Only .csv files can be imported. In Excel use File, Save As, CSV UTF-8.", "error")
        else:
            conn = database.get_db()
            result = csv_tools.import_sales(conn, upload.read(), database.list_reps(conn))
            if result.ok:
                extra = f" {result.duplicates} rows were already saved and were skipped." if result.duplicates else ""
                flash(f"Imported {result.imported} sales.{extra}", "ok")
                return redirect(url_for("dashboard"))
            flash("Nothing was imported. Fix the rows listed below and upload the file again.", "error")
    return render_template("import.html", result=result, columns=csv_tools.REQUIRED_COLUMNS,
                           categories=validators.CATEGORIES)


@app.route("/import/sample.csv")
@login_required
def sample_csv():
    """A ready-to-upload sample with this week's dates. ?bad=1 gives one with mistakes to show validation."""
    conn = database.get_db()
    reps = database.list_reps(conn)
    customers = database.list_customers(conn)
    day = date.today()
    weekdays = []
    while len(weekdays) < 2:
        if day.weekday() < 5:
            weekdays.append(day.isoformat())
        day -= timedelta(days=1)
    rows = []
    picks = [("Fryer oil, 35 lb jug", "Food & Beverage", 1480.00), ("To-go clamshells, case of 200", "Disposables", 912.40),
             ("Degreaser concentrate, 4 gal", "Janitorial", 365.75), ("Half sheet pans, 12 pack", "Smallwares", 642.00),
             ("Commercial blender", "Equipment", 2895.00), ("Nitrile gloves, case", "Disposables", 1210.50)]
    for i, (product, category, amount) in enumerate(picks):
        customer = next(c for c in customers if c["rep_id"] == reps[i % len(reps)]["id"])
        rows.append([weekdays[i % 2], reps[i % len(reps)]["name"], customer["name"], product, category, f"{amount:.2f}"])
    if request.args.get("bad"):
        rows[1][1] = "Pat Unknown"
        rows[2][5] = "-365.75"
        rows[3][0] = (date.today() + timedelta(days=3)).isoformat()
        rows[4][4] = "Furniture"
    body = csv_tools.build_csv(csv_tools.REQUIRED_COLUMNS, rows)
    name = "sample-with-mistakes.csv" if request.args.get("bad") else "sample-weekly-sales.csv"
    return Response(body, mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


@app.route("/export/sales.csv")
@login_required
def export_sales():
    year, month = validators.parse_month(request.args.get("month"))
    first, last = logic.month_bounds(year, month)
    sales = database.sales_between(database.get_db(), first.isoformat(), last.isoformat())
    return Response(csv_tools.sales_csv(sales), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=sales-{year}-{month:02d}.csv"})


@app.route("/export/scorecard.csv")
@login_required
def export_scorecard():
    year, month = validators.parse_month(request.args.get("month"))
    view = build_month(database.get_db(), year, month)
    return Response(csv_tools.scorecard_csv(view["cards"]), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=scorecard-{year}-{month:02d}.csv"})


# ------------------------------------------------------------------ accounts

@app.route("/accounts")
@login_required
def accounts():
    conn = database.get_db()
    flagged = at_risk(conn)
    emails = {r["subject"]: r for r in database.recent_reports(conn, "winback", limit=50)}
    return render_template("accounts.html", accounts=flagged, emails=emails,
                           total_value=sum(a["monthly_value"] for a in flagged))


# ------------------------------------------------------------------ AI (all calls go through Flask)

def _ai_guard():
    """Returns an error response if AI can't run right now, otherwise None."""
    if not ai_client.available():
        return jsonify(ok=False, error="AI isn't set up. Add OPENAI_API_KEY to the .env file."), 503
    last = session.get("ai_last", 0)
    if time.time() - last < AI_COOLDOWN_SECONDS:
        return jsonify(ok=False, error="One moment. Wait a few seconds between AI requests."), 429
    session["ai_last"] = time.time()
    return None


def _ai_reply(text, kind, subject):
    if text is None:
        return jsonify(ok=False, error="The AI service didn't answer. Your numbers are unchanged; try again in a minute."), 502
    report_id = database.save_report(database.get_db(), kind, subject, text)
    return jsonify(ok=True, text=text, id=report_id)


@app.route("/api/ai/summary", methods=["POST"])
@login_required
def ai_summary():
    blocked = _ai_guard()
    if blocked:
        return blocked
    conn = database.get_db()
    year, month = validators.parse_month((request.get_json(silent=True) or {}).get("month"))
    view = build_month(conn, year, month)
    text = ai_client.weekly_summary(config.COMPANY_NAME, view["label"], view["team"], view["cards"], at_risk(conn))
    return _ai_reply(text, "summary", view["label"])


@app.route("/api/ai/coach/<int:rep_id>", methods=["POST"])
@login_required
def ai_coach(rep_id):
    conn = database.get_db()
    if database.get_rep(conn, rep_id) is None:
        return jsonify(ok=False, error="That rep doesn't exist."), 404
    blocked = _ai_guard()
    if blocked:
        return blocked
    today = date.today()
    view = build_month(conn, today.year, today.month)
    card = next(c for c in view["cards"] if c["id"] == rep_id)
    rep_sales = [s for s in view["sales"] if s["rep_id"] == rep_id]
    text = ai_client.coaching_note(card, view["team"], at_risk(conn, rep_id), logic.top_products(rep_sales, 3))
    return _ai_reply(text, "coaching", card["name"])


@app.route("/api/ai/winback/<int:customer_id>", methods=["POST"])
@login_required
def ai_winback(customer_id):
    conn = database.get_db()
    account = next((a for a in at_risk(conn) if a["customer_id"] == customer_id), None)
    if account is None:
        return jsonify(ok=False, error="That account isn't on the at-risk list."), 404
    blocked = _ai_guard()
    if blocked:
        return blocked
    text = ai_client.winback_email(account, config.COMPANY_NAME)
    return _ai_reply(text, "winback", account["customer"])


# ------------------------------------------------------------------ friendly errors

def _error(code, title, message):
    if request.path.startswith("/api/"):
        return jsonify(ok=False, error=message), code
    return render_template("error.html", code=code, title=title, message=message), code


@app.errorhandler(400)
def bad_request(err):
    return _error(400, "That request didn't go through", getattr(err, "description", "") or "Check the form and try again.")


@app.errorhandler(404)
def not_found(_err):
    return _error(404, "Page not found", "That page or record doesn't exist. Use the menu to get back on track.")


@app.errorhandler(413)
def too_large(_err):
    return _error(413, "File too large", "Uploads are limited to 1 MB. Split the CSV into smaller files.")


@app.errorhandler(500)
def server_error(err):
    log.exception("Unhandled error: %s", err)
    return _error(500, "Something went wrong", "The error was logged. Your data is safe; go back and try again.")


if __name__ == "__main__":
    app.run(host=config.HOST, port=config.PORT, debug=config.DEBUG)

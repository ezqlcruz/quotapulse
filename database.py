"""
database.py - Data tier. Everything that touches SQLite lives here.

Every query uses ? placeholders, so values typed by a user are passed to
SQLite separately from the SQL text and can never change what the query does
(this is what blocks SQL injection).
"""

import sqlite3
from datetime import datetime

from flask import g
from werkzeug.security import check_password_hash, generate_password_hash

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reps (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    territory     TEXT NOT NULL,
    monthly_quota REAL NOT NULL CHECK (monthly_quota > 0),
    active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS customers (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    city    TEXT NOT NULL DEFAULT '',
    rep_id  INTEGER NOT NULL REFERENCES reps(id)
);

CREATE TABLE IF NOT EXISTS sales (
    id          INTEGER PRIMARY KEY,
    sale_date   TEXT NOT NULL,              -- YYYY-MM-DD
    rep_id      INTEGER NOT NULL REFERENCES reps(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    product     TEXT NOT NULL,
    category    TEXT NOT NULL,
    amount      REAL NOT NULL CHECK (amount > 0),
    source      TEXT NOT NULL DEFAULT 'form',   -- form, csv or seed
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(sale_date);
CREATE INDEX IF NOT EXISTS idx_sales_customer ON sales(customer_id, sale_date);

-- Holidays fetched from the Nager.Date API, cached so the API is called once per year
CREATE TABLE IF NOT EXISTS holidays (
    country      TEXT NOT NULL,
    year         INTEGER NOT NULL,
    holiday_date TEXT NOT NULL,
    name         TEXT NOT NULL,
    PRIMARY KEY (country, holiday_date, name)
);
CREATE TABLE IF NOT EXISTS holiday_fetches (
    country    TEXT NOT NULL,
    year       INTEGER NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (country, year)
);

-- AI-written summaries, coaching notes and win-back emails are saved for later
CREATE TABLE IF NOT EXISTS ai_reports (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,      -- summary, coaching, winback
    subject    TEXT NOT NULL,
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _now():
    return datetime.now().isoformat(timespec="seconds")


def connect(path=None):
    """Open a connection. Rows come back as dict-like sqlite3.Row objects."""
    path = path or config.DATABASE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    """One connection per web request, stored on Flask's g object."""
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(conn):
    conn.executescript(SCHEMA)
    conn.commit()


# ---------------------------------------------------------------- users

def ensure_admin(conn, username, password):
    """Create or refresh the manager login. Only the hash is stored."""
    hashed = generate_password_hash(password)
    conn.execute(
        "INSERT INTO users (username, password_hash) VALUES (?, ?) "
        "ON CONFLICT(username) DO UPDATE SET password_hash = excluded.password_hash",
        (username, hashed),
    )
    conn.commit()


def check_login(conn, username, password):
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    return row is not None and check_password_hash(row["password_hash"], password)


# ---------------------------------------------------------------- reps

def list_reps(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM reps WHERE active = 1 ORDER BY name")]


def get_rep(conn, rep_id):
    row = conn.execute("SELECT * FROM reps WHERE id = ?", (rep_id,)).fetchone()
    return dict(row) if row else None


def update_quota(conn, rep_id, quota):
    conn.execute("UPDATE reps SET monthly_quota = ? WHERE id = ?", (quota, rep_id))
    conn.commit()


# ---------------------------------------------------------------- customers

def list_customers(conn):
    return [dict(r) for r in conn.execute(
        "SELECT c.*, r.name AS rep_name FROM customers c JOIN reps r ON r.id = c.rep_id ORDER BY c.name"
    )]


def get_customer(conn, customer_id):
    row = conn.execute(
        "SELECT c.*, r.name AS rep_name FROM customers c JOIN reps r ON r.id = c.rep_id WHERE c.id = ?",
        (customer_id,),
    ).fetchone()
    return dict(row) if row else None


def find_or_create_customer(conn, name, rep_id, city=""):
    row = conn.execute("SELECT id FROM customers WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    cur = conn.execute("INSERT INTO customers (name, city, rep_id) VALUES (?, ?, ?)", (name, city, rep_id))
    return cur.lastrowid


# ---------------------------------------------------------------- sales

def add_sale(conn, sale, source="form", commit=True):
    """sale is the cleaned dict from validators.validate_sale."""
    customer_id = find_or_create_customer(conn, sale["customer"], sale["rep_id"])
    cur = conn.execute(
        "INSERT INTO sales (sale_date, rep_id, customer_id, product, category, amount, source, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (sale["sale_date"], sale["rep_id"], customer_id, sale["product"], sale["category"],
         sale["amount"], source, _now()),
    )
    if commit:
        conn.commit()
    return cur.lastrowid


def update_sale(conn, sale_id, sale):
    customer_id = find_or_create_customer(conn, sale["customer"], sale["rep_id"])
    conn.execute(
        "UPDATE sales SET sale_date = ?, rep_id = ?, customer_id = ?, product = ?, category = ?, amount = ? "
        "WHERE id = ?",
        (sale["sale_date"], sale["rep_id"], customer_id, sale["product"], sale["category"],
         sale["amount"], sale_id),
    )
    conn.commit()


def get_sale(conn, sale_id):
    row = conn.execute(
        "SELECT s.*, c.name AS customer FROM sales s JOIN customers c ON c.id = s.customer_id WHERE s.id = ?",
        (sale_id,),
    ).fetchone()
    return dict(row) if row else None


def sales_between(conn, start, end, rep_id=None):
    """All sales from start to end (inclusive, YYYY-MM-DD strings), newest first."""
    sql = (
        "SELECT s.*, r.name AS rep_name, c.name AS customer "
        "FROM sales s JOIN reps r ON r.id = s.rep_id JOIN customers c ON c.id = s.customer_id "
        "WHERE s.sale_date BETWEEN ? AND ?"
    )
    params = [start, end]
    if rep_id:
        sql += " AND s.rep_id = ?"
        params.append(rep_id)
    sql += " ORDER BY s.sale_date DESC, s.id DESC"
    return [dict(r) for r in conn.execute(sql, params)]


def order_history(conn, until):
    """Every customer's orders up to a date, oldest first. Used to find accounts that went quiet."""
    return [dict(r) for r in conn.execute(
        "SELECT s.customer_id, c.name AS customer, c.city, r.id AS rep_id, r.name AS rep_name, "
        "s.sale_date, s.amount FROM sales s JOIN customers c ON c.id = s.customer_id "
        "JOIN reps r ON r.id = c.rep_id WHERE s.sale_date <= ? ORDER BY s.customer_id, s.sale_date",
        (until,),
    )]


def sales_count(conn):
    return conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0]


# ---------------------------------------------------------------- holidays cache

def cached_holidays(conn, country, year):
    """Returns a list of {date, name}, or None if this year was never fetched."""
    fetched = conn.execute(
        "SELECT fetched_at FROM holiday_fetches WHERE country = ? AND year = ?", (country, year)
    ).fetchone()
    if fetched is None:
        return None
    rows = conn.execute(
        "SELECT holiday_date, name FROM holidays WHERE country = ? AND year = ? ORDER BY holiday_date",
        (country, year),
    )
    return [{"date": r["holiday_date"], "name": r["name"]} for r in rows]


def save_holidays(conn, country, year, holidays):
    conn.execute("DELETE FROM holidays WHERE country = ? AND year = ?", (country, year))
    conn.executemany(
        "INSERT OR IGNORE INTO holidays (country, year, holiday_date, name) VALUES (?, ?, ?, ?)",
        [(country, year, h["date"], h["name"]) for h in holidays],
    )
    conn.execute(
        "INSERT INTO holiday_fetches (country, year, fetched_at) VALUES (?, ?, ?) "
        "ON CONFLICT(country, year) DO UPDATE SET fetched_at = excluded.fetched_at",
        (country, year, _now()),
    )
    conn.commit()


def holiday_fetched_at(conn, country, year):
    row = conn.execute(
        "SELECT fetched_at FROM holiday_fetches WHERE country = ? AND year = ?", (country, year)
    ).fetchone()
    return row["fetched_at"] if row else None


# ---------------------------------------------------------------- AI reports

def save_report(conn, kind, subject, content):
    cur = conn.execute(
        "INSERT INTO ai_reports (kind, subject, content, created_at) VALUES (?, ?, ?, ?)",
        (kind, subject, content, _now()),
    )
    conn.commit()
    return cur.lastrowid


def recent_reports(conn, kind, subject=None, limit=3):
    sql, params = "SELECT * FROM ai_reports WHERE kind = ?", [kind]
    if subject:
        sql += " AND subject = ?"
        params.append(subject)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    return [dict(r) for r in conn.execute(sql, params)]

"""
config.py - Loads every setting from environment variables.

load_dotenv() reads the local .env file (which is never committed) into the
environment, then each setting is read with os.getenv(). Secrets have no
default in the code, so a missing secret shows up as a clear startup error
instead of a hidden fallback value.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _bool(name, default="false"):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _float(name, default):
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return float(default)


# --- Secrets (required, no defaults in code) ---
SECRET_KEY = os.getenv("SECRET_KEY", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# --- App settings ---
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "manager")
COMPANY_NAME = os.getenv("COMPANY_NAME", "Magnolia Restaurant Supply")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5.4-nano")
DATABASE_PATH = BASE_DIR / os.getenv("DATABASE_PATH", "data/quotapulse.db")

# --- Business rules ---
BASE_COMMISSION_RATE = _float("BASE_COMMISSION_RATE", "0.05")     # paid on sales up to quota
ABOVE_QUOTA_RATE = _float("ABOVE_QUOTA_RATE", "0.08")             # paid on sales above quota
AT_RISK_MULTIPLIER = _float("AT_RISK_MULTIPLIER", "1.5")          # quiet for 1.5x the usual gap = at risk

# --- Nager.Date public holiday API (third-party, no key needed) ---
HOLIDAY_API_URL = os.getenv("HOLIDAY_API_URL", "https://date.nager.at/api/v3/PublicHolidays")
HOLIDAY_COUNTRY = os.getenv("HOLIDAY_COUNTRY", "US")
HOLIDAY_REGION = os.getenv("HOLIDAY_REGION", "")   # e.g. US-AL to also count state-only holidays

# --- Server ---
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "5088"))
DEBUG = _bool("FLASK_DEBUG")


def check_required():
    """Stop at startup with a readable message if a required secret is missing."""
    missing = [name for name, value in (("SECRET_KEY", SECRET_KEY), ("ADMIN_PASSWORD", ADMIN_PASSWORD)) if not value]
    if missing:
        raise SystemExit(
            "Missing required setting(s): " + ", ".join(missing) +
            ". Copy .env.example to .env and fill them in."
        )

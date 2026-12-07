"""
holidays_api.py - Integration with the Nager.Date public holiday API.

Why it matters to the business: the month-end forecast divides sales by the
number of selling days. A holiday is a day the trucks don't run, so counting
it would make every rep look like they have more time left than they do.

Flow:
  1. Look in the SQLite cache first, so the API is only called once per year.
  2. On a cache miss (or a manual refresh) call
     GET https://date.nager.at/api/v3/PublicHolidays/{year}/{country}
  3. Keep only nationwide holidays (plus the state ones if HOLIDAY_REGION is set)
     and save them to the cache.
  4. If the API is down, fall back to the cache. If there is no cache either,
     the app still works and counts every weekday as a selling day, and the
     dashboard says so.

No API key is needed, so nothing secret is sent. The browser never calls this
API; only Flask does.
"""

import logging

import requests

import config
import database

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 6


class HolidayResult:
    def __init__(self, holidays, status, fetched_at=None):
        self.holidays = holidays          # list of {"date": "YYYY-MM-DD", "name": "..."}
        self.status = status              # live, cached or unavailable
        self.fetched_at = fetched_at

    @property
    def dates(self):
        return {h["date"] for h in self.holidays}


def _keep(item):
    """Nationwide public holidays, plus state holidays for the configured region."""
    if "Public" not in (item.get("types") or ["Public"]):
        return False
    if item.get("global"):
        return True
    return bool(config.HOLIDAY_REGION) and config.HOLIDAY_REGION in (item.get("counties") or [])


def fetch_from_api(year, country):
    """Call Nager.Date. Returns a clean list, or raises if anything goes wrong."""
    url = f"{config.HOLIDAY_API_URL}/{int(year)}/{country}"
    response = requests.get(url, timeout=TIMEOUT_SECONDS, headers={"Accept": "application/json"})
    response.raise_for_status()                       # 4xx / 5xx -> exception
    data = response.json()                            # bad JSON -> exception
    if not isinstance(data, list):
        raise ValueError("Unexpected response shape from holiday API")

    holidays, seen = [], set()
    for item in data:
        if not isinstance(item, dict) or not _keep(item):
            continue
        day = str(item.get("date", ""))[:10]
        if len(day) != 10 or day in seen:
            continue
        seen.add(day)
        holidays.append({"date": day, "name": str(item.get("name") or item.get("localName") or "Holiday")})
    return holidays


def get_holidays(conn, year, refresh=False):
    country = config.HOLIDAY_COUNTRY
    cached = database.cached_holidays(conn, country, year)

    if cached is not None and not refresh:
        return HolidayResult(cached, "cached", database.holiday_fetched_at(conn, country, year))

    try:
        holidays = fetch_from_api(year, country)
        database.save_holidays(conn, country, year, holidays)
        return HolidayResult(holidays, "live", database.holiday_fetched_at(conn, country, year))
    except (requests.RequestException, ValueError) as exc:
        log.warning("Holiday API failed for %s %s: %s", country, year, exc)
        if cached is not None:
            return HolidayResult(cached, "cached", database.holiday_fetched_at(conn, country, year))
        return HolidayResult([], "unavailable")

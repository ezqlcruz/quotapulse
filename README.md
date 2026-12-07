# QuotaPulse

A sales pace dashboard for a small wholesale distributor. The sales manager logs orders or uploads the weekly CSV export. QuotaPulse then shows where the month will land, which reps are behind and by how much a day, what each rep has earned in commission, and which restaurant customers have stopped ordering on their usual schedule. It also writes the weekly note to the owner.

The demo company is Magnolia Restaurant Supply, a made-up distributor with 6 reps selling disposables, smallwares, janitorial supplies and food service products to 48 restaurants.

Built with Python and Flask for the ISMN 5650 final project.

![Architecture diagram](docs/architecture.png)

## The problem

Most small distributors track sales in a spreadsheet. Every Monday the sales manager spends an hour or two copying numbers, working out percent to quota, and guessing whether the month will close. The guess comes too late to fix anything:

- A rep who is behind on the 5th can still recover. On the 25th they can't.
- Forecasts that ignore holidays are wrong. Christmas week has fewer selling days, so a rep looks further ahead than they are.
- A restaurant that usually orders every week quietly switches to a competitor, and nobody notices for a month.
- Commission is worked out by hand at month end, so reps don't know where they stand.

## What the app does

| Feature | Where it lives |
|---|---|
| Headline pace sentence, month-end forecast, money needed per selling day | `logic.forecast`, `logic.team_summary`, `templates/dashboard.html` |
| Pace chart: cumulative sales against the quota line, with the forecast extended to month end | `/api/pace`, `logic.pace_series`, `static/js/dashboard.js` |
| Selling-day strip with public holidays from the Nager.Date API | `holidays_api.py`, `logic.selling_days`, `logic.calendar_strip` |
| Rep lanes ranked by forecast with status (on pace, close, behind) | `logic.rep_scorecards`, `logic.pace_status` |
| Tiered commission (5% up to quota, 8% above it) and quota editing | `logic.commission`, `/reps/<id>`, `/reps/<id>/quota` |
| Quiet accounts: customers past 1.5x their usual reorder gap, ranked by monthly value | `logic.at_risk_accounts`, `/accounts` |
| Log or edit a sale with client and server validation | `/sales/new`, `/sales/<id>/edit`, `static/js/forms.js`, `validators.py` |
| All-or-nothing CSV import with duplicate detection, CSV exports | `csv_tools.py`, `/import`, `/export/*.csv` |
| AI weekly summary, rep coaching note and customer check-in email | `ai_client.py`, `/api/ai/*`, `static/js/ai.js` |
| Manager sign-in with hashed password, CSRF protection, security headers | `app.py`, `database.py` |

## Running it

Requires Python 3.10 or newer.

```bash
git clone https://github.com/ezqlcruz/quotapulse.git
cd quotapulse
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
```

Open `.env` and set at least `SECRET_KEY`, `ADMIN_PASSWORD` and `OPENAI_API_KEY`. Then:

```bash
python app.py
```

Open http://127.0.0.1:5088 and sign in with the `ADMIN_USERNAME` and `ADMIN_PASSWORD` from your `.env`. The first time it starts, the app creates `data/quotapulse.db` and loads about three months of demo sales that end on today's date.

On a Mac, `./run.sh` does all of the setup after the `.env` step, runs the tests, starts the app and opens the browser.

To reset the demo data (for example right before a demo), stop the app and run:

```bash
python seed.py
```

To run the tests:

```bash
python -m unittest discover tests
```

## Environment variables

All configuration comes from `.env` (see `.env.example`). Nothing secret is written in the code, and `.env` is listed in `.gitignore`.

| Variable | Required | What it is |
|---|---|---|
| `SECRET_KEY` | yes | Signs the Flask session cookie. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ADMIN_USERNAME` | no (default `manager`) | Username for the manager account created on startup |
| `ADMIN_PASSWORD` | yes | Password for that account. Only a hash is stored in the database |
| `OPENAI_API_KEY` | no | Class API key. Without it the AI buttons are disabled and everything else still works |
| `OPENAI_MODEL` | no (default `gpt-5.4-nano`) | Model name |
| `COMPANY_NAME` | no | Shown in the header and used in AI-written text |
| `BASE_COMMISSION_RATE`, `ABOVE_QUOTA_RATE` | no (default `0.05`, `0.08`) | Commission plan |
| `AT_RISK_MULTIPLIER` | no (default `1.5`) | How far past their usual gap a customer must be to show as quiet |
| `HOLIDAY_API_URL` | no | Nager.Date endpoint |
| `HOLIDAY_COUNTRY` | no (default `US`) | Country code for holidays |
| `HOLIDAY_REGION` | no | Also count state holidays, e.g. `US-AL` |
| `DATABASE_PATH` | no (default `data/quotapulse.db`) | SQLite file |
| `HOST`, `PORT`, `FLASK_DEBUG` | no (default `127.0.0.1`, `5088`, `false`) | Server settings |

## Project layout

```
app.py            Flask routes, sign-in, CSRF check, security headers, error pages
logic.py          business rules: selling days, forecast, commission, scorecards, at-risk accounts
validators.py     server-side input validation
database.py       SQLite schema and every query (parameterized)
holidays_api.py   Nager.Date client with SQLite cache and fallback
ai_client.py      OpenAI client for summaries, coaching notes and check-in emails
csv_tools.py      CSV import (all-or-nothing, duplicate check) and export (formula-safe)
config.py         loads .env into settings
seed.py           demo data that always ends on today's date
templates/        Jinja templates, all extending base.html
static/css/       custom stylesheet
static/js/        forms.js (validation), dashboard.js (chart), ai.js (AI buttons), vendor/chart.umd.min.js
static/fonts/     Bricolage Grotesque and Public Sans, served locally
tests/            unit tests for the rules, validation, CSV safety and the API parser
docs/             architecture and request-flow diagrams
```

## Security choices

- Secrets are only in `.env`, which is in `.gitignore`. `.env.example` shows the names with placeholder values.
- The manager password is hashed with Werkzeug before it is stored. Five wrong tries lock sign-in for 30 seconds.
- Every page except sign-in requires a session. The session cookie is `HttpOnly` and `SameSite=Lax`.
- Every POST, including the JavaScript `fetch` calls, must carry a per-session CSRF token or it gets a 400.
- Every field is validated again on the server in `validators.py`, even though the browser checks it first. Bad input gets a specific message, never a stack trace.
- All SQL uses `?` placeholders, so typed input can't change a query.
- CSV uploads are capped at 1 MB and 2,000 rows, must be `.csv`, and are imported in one transaction. Exported cells that start with `=`, `+`, `-` or `@` are escaped so Excel won't run them as formulas.
- The browser never calls Nager.Date or OpenAI. Both go through Flask, so no key or outside URL reaches the client. A Content Security Policy only allows scripts, fonts and connections from the app itself.
- AI text is inserted with `textContent`, never as HTML, and AI requests are limited to one every 8 seconds per session.

## Integrations

- **Nager.Date public holiday API** (third-party, no key): `holidays_api.py` requests `GET /api/v3/PublicHolidays/{year}/US`, keeps nationwide holidays, and saves them in the `holidays` table so the API is called once a year. The forecast uses them to count selling days. If the API is down, the saved calendar is used; if there is none, every weekday counts and the dashboard says so.
- **OpenAI gpt-5.4-nano** (class key): `ai_client.py` turns numbers Python already calculated into the weekly owner summary, a coaching note for a rep, and a check-in email for a quiet customer. Results are saved in `ai_reports`. If the call fails, the page shows a message and nothing else is affected.
- **CSV files**: import the weekly sales export, and download the month's sales or the rep scorecard.

Possible next integrations: pulling orders straight from QuickBooks or the distributor's order system instead of a CSV, emailing the weekly summary to the owner automatically, sending reps a text when they fall behind pace, and Google Maps routes for visiting quiet accounts.

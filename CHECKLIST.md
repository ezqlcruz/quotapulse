# Requirements checklist: QuotaPulse

## Presentation tier (client side)
- [x] HTML pages built with Flask/Jinja templates, using a shared base layout (`templates/base.html`, extended by every page)
- [x] Custom CSS styling with a consistent color scheme and typography (`static/css/style.css`, no framework, locally served Bricolage Grotesque and Public Sans)
- [x] JavaScript used in a meaningful way: client-side validation on every form (`static/js/forms.js`), the pace chart loaded from `/api/pace` (`dashboard.js`), and AI buttons that call Flask with `fetch` (`ai.js`)
- [x] Usable on both a computer and a phone screen (rep lanes, tables, the day strip and forms all re-flow under 700 px)

## Application tier (server side)
- [x] Flask application with at least three routes, at least one POST (`/`, `/reps/<id>`, `/sales`, `/accounts`, `/import`, `/api/pace`; POST routes include `/sales/new`, `/sales/<id>/edit`, `/import`, `/reps/<id>/quota`, `/holidays/refresh`, `/api/ai/*`)
- [x] Business logic in Python: selling days, run-rate forecast, pace status, money needed per day, tiered commission, at-risk accounts, top products (`logic.py`)
- [x] Input validation and error handling with friendly messages (`validators.py`, CSV row errors in `csv_tools.py`, error pages in `app.py`)

## Data tier
- [x] Data saved and loaded between sessions using SQLite (`database.py`, `data/quotapulse.db`)

## Configuration and security
- [x] All secrets loaded from environment variables (`config.py`)
- [x] `.env` used locally, listed in `.gitignore`, never committed
- [x] `.env.example` with placeholder values
- [x] No calls to external services from JavaScript; the holiday API and OpenAI are only called by Flask

## Integration
- [x] AI API (gpt-5.4-nano, class key) with a clear business purpose: weekly owner summary, rep coaching note, customer check-in email (`ai_client.py`)
- [x] Third-party API other than AI: Nager.Date public holidays, used to count selling days in the forecast (`holidays_api.py`)
- [x] File import/export: CSV import of the weekly sales export and CSV downloads of sales and scorecards (`csv_tools.py`)

## GitHub repository and documentation
- [x] Code in a new repository created for this project
- [x] Repository is public, or the instructor is added as a collaborator
- [x] `README.md` explaining what the app does, how to install and run it, and the environment variables it needs

## Bonus
- [x] Database (+5): SQLite. Create (log a sale, CSV import, saved AI text, holiday cache), read (every page), update (edit a sale, change a quota)
- [x] Third-party API other than AI (+5): Nager.Date, shown on the dashboard's selling-day strip and explained in the technical tour

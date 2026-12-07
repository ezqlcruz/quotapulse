"""
ai_client.py - Integration with the OpenAI API (gpt-5.4-nano, class key).

Three jobs a sales manager would otherwise write by hand:
  1. weekly_summary  - the Monday note to the owner about where the team stands
  2. coaching_note   - a short, specific plan for one rep who is behind
  3. winback_email   - a check-in email to a customer who has gone quiet

Python does all the math first (logic.py). The AI only gets the finished
numbers and is told to use nothing else, so it writes the words but never
invents the figures.

The key is read from the environment by config.py. If it is missing, or the
call fails for any reason (network, bad key, rate limit), these functions
return None and the page shows a friendly message instead of crashing.
"""

import logging

import config

log = logging.getLogger(__name__)
_client = None


def available():
    return bool(config.OPENAI_API_KEY)


def _get_client():
    global _client
    if _client is None:
        from openai import OpenAI
        _client = OpenAI(api_key=config.OPENAI_API_KEY, timeout=30)
    return _client


def _ask(system, user):
    if not available():
        return None
    try:
        response = _get_client().chat.completions.create(
            model=config.OPENAI_MODEL,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return (response.choices[0].message.content or "").strip() or None
    except Exception as exc:          # every failure is handled the same way: log it, return None
        log.error("AI request failed: %s", exc)
        return None


def _money(value):
    return f"${value:,.0f}"


def weekly_summary(company, month_label, team, cards, accounts):
    system = (
        "You are the sales manager at a restaurant supply distributor writing the weekly update "
        "to the owner. Use only the numbers given. Plain business English, no hype, no emojis, "
        "no headings. Three short paragraphs: where the team stands against quota and the forecast, "
        "which reps need help and why, and which customer accounts to call this week. Under 170 words."
    )
    rep_lines = "\n".join(
        f"- {c['name']} ({c['territory']}): sold {_money(c['sold'])} of {_money(c['monthly_quota'])}, "
        f"forecast {c['forecast_pct']:.0%}, status {c['status']}, needs {_money(c['needed_per_day'])}/day"
        for c in cards
    )
    account_lines = "\n".join(
        f"- {a['customer']} ({a['rep_name']}): quiet {a['days_quiet']} days, usually orders every "
        f"{a['usual_gap']:.0f} days, worth about {_money(a['monthly_value'])}/month"
        for a in accounts[:5]
    ) or "- none"
    user = (
        f"Company: {company}\nMonth: {month_label}\n"
        f"Team: sold {_money(team['sold'])} of {_money(team['quota'])} quota, "
        f"{team['elapsed']} of {team['total']} selling days used, forecast {team['forecast_pct']:.0%} "
        f"({_money(team['forecast'])}), needs {_money(team['needed_per_day'])} per selling day from here.\n"
        f"Reps:\n{rep_lines}\nQuiet accounts:\n{account_lines}"
    )
    return _ask(system, user)


def coaching_note(rep, team, accounts, top):
    system = (
        "You are a supportive but direct sales manager writing a coaching note to one of your reps "
        "at a restaurant supply distributor. Use only the numbers given. Start with where they stand, "
        "then give three specific actions for the rest of the month (name the quiet accounts if there "
        "are any). Plain text, a short paragraph plus a three-item list using hyphens. Under 140 words."
    )
    account_lines = "\n".join(
        f"- {a['customer']}: quiet {a['days_quiet']} days (usually every {a['usual_gap']:.0f}), "
        f"average order {_money(a['avg_order'])}" for a in accounts
    ) or "- none"
    product_lines = ", ".join(p["product"] for p in top) or "n/a"
    user = (
        f"Rep: {rep['name']}, territory {rep['territory']}\n"
        f"Sold {_money(rep['sold'])} of {_money(rep['monthly_quota'])} quota "
        f"({rep['pct_to_quota']:.0%}), forecast {rep['forecast_pct']:.0%}, status {rep['status']}.\n"
        f"Needs {_money(rep['needed_per_day'])} per selling day for the {team['remaining']} selling days left.\n"
        f"Average order {_money(rep['avg_order'])} across {rep['orders']} orders.\n"
        f"Their quiet accounts:\n{account_lines}\nTheir best sellers this month: {product_lines}"
    )
    return _ask(system, user)


def winback_email(account, company):
    system = (
        "Write a short, warm check-in email from a restaurant supply sales rep to a restaurant customer "
        "who has not ordered in a while. Do not guilt them, do not invent discounts or promises. Offer "
        "to bring by samples or set up a standing order. Include a subject line on the first line as "
        "'Subject: ...'. Under 110 words. Sign with the rep's first name and the company name."
    )
    user = (
        f"Customer: {account['customer']} in {account['city'] or 'their city'}\n"
        f"Rep: {account['rep_name']}\nCompany: {company}\n"
        f"Last order: {account['last_order']} ({account['days_quiet']} days ago). "
        f"They usually order about every {account['usual_gap']:.0f} days."
    )
    return _ask(system, user)

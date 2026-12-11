"""Build the contribution streak card (streak.svg) straight from GitHub's data.

Reads the same contribution calendar that GitHub shows on the profile
(private contributions included when "Private contributions" is turned on),
so the card always matches the graph and never serves a stale cached copy.

Usage:  GITHUB_TOKEN=... GH_USER=<login> python streak.py <output.svg>
"""

import datetime as dt
import json
import os
import sys
import urllib.request

API = "https://api.github.com/graphql"

# tokyonight, to match the other cards
BG = "#1a1b27"
ACCENT = "#70a5fd"   # labels
VALUE = "#38bdae"    # numbers
RING = "#bf91f3"
MUTED = "#9aa5ce"    # date ranges
DIVIDER = "#2b2d3f"


def graphql(query, variables, token):
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(
        API,
        data=body,
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    return data["data"]


def fetch_calendar(user, token):
    """Return {date: count} for every day since the account was created."""
    created = graphql(
        "query($login: String!) { user(login: $login) { createdAt } }",
        {"login": user},
        token,
    )["user"]["createdAt"]
    start = dt.datetime.fromisoformat(created.replace("Z", "+00:00"))
    now = dt.datetime.now(dt.timezone.utc)

    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar { weeks { contributionDays { date contributionCount } } }
        }
      }
    }"""
    days = {}
    # The API returns at most one year per request.
    for year in range(start.year, now.year + 1):
        frm = max(start, dt.datetime(year, 1, 1, tzinfo=dt.timezone.utc))
        to = min(now, dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc))
        cal = graphql(
            query,
            {"login": user, "from": frm.isoformat(), "to": to.isoformat()},
            token,
        )["user"]["contributionsCollection"]["contributionCalendar"]
        for week in cal["weeks"]:
            for day in week["contributionDays"]:
                days[dt.date.fromisoformat(day["date"])] = day["contributionCount"]
    return days


def compute(days, today):
    """Total contributions, first contribution day, current and longest streak."""
    days = {d: c for d, c in days.items() if d <= today}
    active = sorted(d for d, c in days.items() if c > 0)
    total = sum(days.values())
    first = active[0] if active else None

    longest = (0, None, None)
    run_start = prev = None
    for d in active:
        if prev is not None and d - prev == dt.timedelta(days=1):
            pass
        else:
            run_start = d
        prev = d
        length = (d - run_start).days + 1
        if length > longest[0]:
            longest = (length, run_start, d)

    # Today still counts as "in progress": a streak that ended yesterday is still current.
    current = (0, None, None)
    end = today if days.get(today, 0) > 0 else today - dt.timedelta(days=1)
    if days.get(end, 0) > 0:
        start = end
        while days.get(start - dt.timedelta(days=1), 0) > 0:
            start -= dt.timedelta(days=1)
        current = ((end - start).days + 1, start, end)

    return total, first, current, longest


def fmt_day(d, today):
    text = f"{d:%b} {d.day}"
    return text if d.year == today.year else f"{text}, {d.year}"


def fmt_range(start, end, today):
    if start is None:
        return ""
    if start == end:
        return fmt_day(start, today)
    return f"{fmt_day(start, today)} - {fmt_day(end, today)}"


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render(total, first, current, longest, today):
    since = f"{fmt_day(first, today)} - Present" if first else ""
    font = "font-family=\"'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif\""

    # Wide, short banner: sized to sit under the stats + top-languages row
    # (both shown 170 px tall in the README, about 680 px wide together).
    w, h = 680, 170
    third = w / 3
    xs = (third / 2, w / 2, w - third / 2)

    def column(x, value, label, sub):
        return f"""
  <g text-anchor="middle" {font}>
    <text x="{x}" y="74" fill="{VALUE}" font-size="28" font-weight="700">{value}</text>
    <text x="{x}" y="126" fill="{ACCENT}" font-size="14" font-weight="600">{esc(label)}</text>
    <text x="{x}" y="148" fill="{MUTED}" font-size="12">{esc(sub)}</text>
  </g>"""

    flame = (
        "M0,-11 C4,-6 7,-3 7,2 C7,7 4,10 0,10 C-4,10 -7,7 -7,2 "
        "C-7,-1 -5,-3 -4,-5 C-4,-2 -2,0 0,0 C1,-3 0,-7 0,-11 Z"
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Total contributions {total}, current streak {current[0]} days, longest streak {longest[0]} days">
  <rect width="{w}" height="{h}" rx="10" fill="{BG}"/>
  <line x1="{third:.1f}" y1="24" x2="{third:.1f}" y2="{h - 24}" stroke="{DIVIDER}" stroke-width="1"/>
  <line x1="{2 * third:.1f}" y1="24" x2="{2 * third:.1f}" y2="{h - 24}" stroke="{DIVIDER}" stroke-width="1"/>
{column(xs[0], f"{total:,}", "Total Contributions", since)}
  <circle cx="{xs[1]}" cy="64" r="36" fill="none" stroke="{RING}" stroke-width="5"/>
  <circle cx="{xs[1]}" cy="28" r="13" fill="{BG}"/>
  <path d="{flame}" transform="translate({xs[1]} 28)" fill="{RING}"/>
{column(xs[1], current[0], "Current Streak", fmt_range(current[1], current[2], today))}
{column(xs[2], longest[0], "Longest Streak", fmt_range(longest[1], longest[2], today))}
</svg>
"""


def main():
    out = sys.argv[1]
    user = os.environ["GH_USER"]
    token = os.environ["GITHUB_TOKEN"]
    days = fetch_calendar(user, token)
    today = max(days)  # last day of GitHub's calendar
    total, first, current, longest = compute(days, today)
    print(f"total={total} first={first} current={current} longest={longest}")
    with open(out, "w", encoding="utf-8") as f:
        f.write(render(total, first, current, longest, today))


if __name__ == "__main__":
    main()

"""Draw the GitHub activity panel (contributions, streak, languages, snake) in the portfolio's identity.

    GITHUB_TOKEN=… python scripts/build_activity.py --snake snake.svg --out activity.svg --mobile activity-mobile.svg

Run every day by .github/workflows/snake.yml. The workflow's own token is enough: everything here is what
a visitor can see on the profile, so there is no personal token to renew.
"""
import argparse
import collections
import datetime
import json
import os
import pathlib
import re
import urllib.request

from build_assets import (BODY, CRIMSON, FLARE, GLASS, GLASS_BORDER, MONO, PAPER, SERIF, USER, Svg, glow, panel)

LABEL = "#a5a8b2"
# Shades of the brand instead of GitHub's language colours; the names and percentages carry the meaning.
SHADES = [FLARE, PAPER, "#8f949f", "#f08a85", "#7a1010", "#6b422e"]


def query(text):
    request = urllib.request.Request("https://api.github.com/graphql", json.dumps({"query": text}).encode(),
                                     {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": USER})
    with urllib.request.urlopen(request, timeout=60) as response:
        body = json.load(response)
    if body.get("errors"):
        raise SystemExit(f"GitHub API: {body['errors']}")
    return body["data"]["user"]


def fetch():
    user = query(f'''{{user(login:"{USER}"){{createdAt pullRequests{{totalCount}}
      repositories(first:100,ownerAffiliations:OWNER,privacy:PUBLIC){{totalCount nodes{{isFork
        languages(first:20){{edges{{size node{{name}}}}}}}}}}}}}}''')
    today = datetime.date.today()
    years = " ".join(f'''y{y}:contributionsCollection(from:"{y}-01-01T00:00:00Z",to:"{y}-12-31T23:59:59Z")
      {{contributionCalendar{{weeks{{contributionDays{{date contributionCount}}}}}}}}'''
                     for y in range(int(user["createdAt"][:4]), today.year + 1))
    days = {}
    for year in query(f'{{user(login:"{USER}"){{{years}}}}}').values():
        for week in year["contributionCalendar"]["weeks"]:
            days |= {day["date"]: day["contributionCount"] for day in week["contributionDays"]}
    languages = collections.Counter()
    for repository in user["repositories"]["nodes"]:
        if not repository["isFork"]:
            for edge in repository["languages"]["edges"]:
                languages[edge["node"]["name"]] += edge["size"]
    return {"days": days, "languages": languages, "pull_requests": user["pullRequests"]["totalCount"],
            "repositories": user["repositories"]["totalCount"]}


def streaks(days, today):
    """(current length, longest length, its first day, its last day). A day without contributions yet does
    not end the current streak until it is over."""
    longest, run, first, best = 0, 0, None, (None, None)
    for date in sorted(d for d in days if d <= today.isoformat()):
        if days[date]:
            run, first = run + 1, first if run else date
            if run > longest:
                longest, best = run, (first, date)
        elif date != today.isoformat():
            run = 0
    return run, longest, *best


def short(date):
    day = datetime.date.fromisoformat(date)
    return f"{day:%b} {day.day}, {day.year}"


def card(svg, x, y, w, h, fill=GLASS, stroke=GLASS_BORDER):
    svg.add(f'<rect x="{x + .5}" y="{y + .5}" width="{w - 1}" height="{h - 1}" rx="15.5" fill="{fill}" stroke="{stroke}"/>')


def ring(svg, cx, cy, r, value, share):
    around = 2 * 3.14159 * r
    svg.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#ffffff" stroke-opacity=".18" stroke-width="7"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{PAPER}" stroke-width="7" stroke-linecap="round" '
            f'stroke-dasharray="{max(share, .001) * around:.1f} {around:.1f}" transform="rotate(-90 {cx} {cy})"/>')
    svg.text(cx, cy + 16, str(value), SERIF, 46, "#ffffff", "middle")


def tile(svg, x, y, w, h, label, value):
    card(svg, x, y, w, h)
    svg.text(x + 18, y + 26, f"# {label}", MONO, 11.5, LABEL)
    svg.text(x + 18, y + h - 15, f"{value:,}", SERIF, 32, PAPER)


def languages(svg, x, y, w, h, sizes, columns):
    """`columns`: where each column of names starts, as a share of the width."""
    card(svg, x, y, w, h)
    svg.text(x + 18, y + 26, "# languages", MONO, 11.5, LABEL)
    total, top = sum(sizes.values()) or 1, sizes.most_common(len(SHADES))
    svg.defs.append(f'<clipPath id="bar"><rect x="{x + 18}" y="{y + 40}" width="{w - 36}" height="9" rx="4.5"/></clipPath>')
    svg.add(f'<g clip-path="url(#bar)"><rect x="{x + 18}" y="{y + 40}" width="{w - 36}" height="9" fill="#3a3a3a"/>')
    left = x + 18
    for shade, (_, size) in zip(SHADES, top):
        width = size / total * (w - 36)
        svg.add(f'<rect x="{left:.1f}" y="{y + 40}" width="{width:.1f}" height="9" fill="{shade}"/>')
        left += width
    svg.add("</g>")
    for i, (shade, (name, size)) in enumerate(zip(SHADES, top)):
        cx, cy = x + 18 + columns[i % len(columns)] * (w - 36), y + 74 + i // len(columns) * 24
        svg.add(f'<circle cx="{cx + 5}" cy="{cy - 5}" r="5" fill="{shade}"/>')
        svg.text(cx + 17, cy, f"{name} {size / total:.1%}", SERIF, 15, BODY)


def snake(svg, path, x, y, w, h):
    """The snake's own animated drawing, placed inside the panel."""
    source = path.read_text(encoding="utf-8")
    box = re.search(r'viewBox="([^"]+)"', source)[1]
    inner = source[source.index(">", source.index("<svg")) + 1:source.rindex("</svg>")]
    card(svg, x, y, w, h)
    svg.add(f'<svg x="{x + 10}" y="{y + 6}" width="{w - 20}" height="{h - 12}" viewBox="{box}">{inner}</svg>')


def draw(data, snake_path, today, mobile):
    current, longest, first, last = streaks(data["days"], today)
    year_ago = (today - datetime.timedelta(days=365)).isoformat()
    recent = sum(n for d, n in data["days"].items() if year_ago < d <= today.isoformat())
    tiles = [("contributions", sum(data["days"].values())), ("in the last year", recent),
             ("pull requests", data["pull_requests"]), ("public repos", data["repositories"])]
    title = (f"GitHub activity: {tiles[0][1]:,} contributions, {recent:,} in the last year; current streak {current} days, "
             f"longest {longest} days")
    period = [short(first), f"to {short(last)}"] if longest else []
    share = current / longest if longest else 0
    if mobile:
        svg = Svg("activity-mobile.svg", 390, 698, title)
        panel(svg)
        glow(svg, "ember", 195, 349, 230, 345, "#a00a12", 0.8)
        svg.command(24, 42, "git log --graph")
        card(svg, 24, 64, 342, 156, CRIMSON, "#6b422e")
        ring(svg, 98, 142, 50, current, share)
        svg.text(172, 108, "day streak", SERIF, 24, "#ffffff")
        svg.text(172, 142, f"# longest: {longest} days", MONO, 12.5, "#e3c9c9")
        for i, line in enumerate(period):
            svg.text(172, 166 + i * 20, line, SERIF, 15, "#ffffff")
        for i, (label, value) in enumerate(tiles):
            tile(svg, 24 + i % 2 * 175, 232 + i // 2 * 92, 167, 82, label, value)
        languages(svg, 24, 416, 342, 140, data["languages"], (0, .46))
        snake(svg, snake_path, 24, 568, 342, 100)
    else:
        svg = Svg("activity.svg", 846, 606, title)
        panel(svg)
        glow(svg, "ember", 423, 303, 450, 300, "#a00a12", 0.8)
        svg.command(38, 46, "git log --graph")
        card(svg, 38, 70, 236, 292, CRIMSON, "#6b422e")
        ring(svg, 156, 156, 58, current, share)
        svg.text(156, 256, "day streak", SERIF, 25, "#ffffff", "middle")
        svg.text(156, 292, f"# longest: {longest} days", MONO, 12.5, "#e3c9c9", "middle")
        for i, line in enumerate(period):
            svg.text(156, 316 + i * 20, line, SERIF, 15, "#ffffff", "middle")
        for i, (label, value) in enumerate(tiles):
            tile(svg, 288 + i % 2 * 265, 70 + i // 2 * 92, 255, 82, label, value)
        languages(svg, 288, 254, 520, 108, data["languages"], (0, .32, .72))
        snake(svg, snake_path, 38, 376, 770, 194)
    svg.add("</g>")
    return svg


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("snake", "out", "mobile"):
        parser.add_argument(f"--{name}", type=pathlib.Path, required=True)
    args = parser.parse_args()
    data, today = fetch(), datetime.date.today()
    draw(data, args.snake, today, False).save(args.out)
    draw(data, args.snake, today, True).save(args.mobile)


if __name__ == "__main__":
    main()

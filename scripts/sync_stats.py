#!/usr/bin/env python3
"""Sync live GitHub contribution stats and repository star counts into Minty Fresh SVGs."""

from __future__ import annotations

import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "AlexShen-Oguri")
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

REPOS = [
    {"name": "visualize-my-task", "svg": ASSETS / "project-1.svg"},
    {"name": "glass-note", "svg": ASSETS / "project-2.svg"},
]

LEVEL_COLORS = {
    "NONE": "#17231f",
    "FIRST_QUARTILE": "#214a3b",
    "SECOND_QUARTILE": "#32735b",
    "THIRD_QUARTILE": "#52c797",
    "FOURTH_QUARTILE": "#8fffd0",
}

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalPullRequestContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            contributionLevel
          }
        }
      }
    }
    p1: repository(name: "visualize-my-task") {
      stargazerCount
    }
    p2: repository(name: "glass-note") {
      stargazerCount
    }
  }
}
"""


def fetch_github_stats(token: str) -> dict:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "mintyfresh-profile-sync",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {detail}") from exc

    if body.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors: {body['errors']}")
    return body["data"]["user"]


def format_stars(count: int) -> str:
    if count >= 1000:
        return f"{count / 1000:.1f}k"
    return str(count)


def update_project_stars(svg_path: Path, stars: int) -> None:
    text = svg_path.read_text(encoding="utf-8")
    star_label = f"★ {format_stars(stars)}  ↗"
    updated, count = re.subn(r"★\s*[0-9.,kKmM]+\s*↗", star_label, text)
    if count == 0:
        raise RuntimeError(f"Could not find star placeholder in {svg_path}")
    svg_path.write_text(updated, encoding="utf-8")


def build_smooth_path(points: list[tuple[float, float]]) -> str:
    if not points:
        return "M 14 118 L 324 118"
    if len(points) == 1:
        x, y = points[0]
        return f"M {x:.1f} {y:.1f}"
    parts = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        cx = (x0 + x1) / 2.0
        parts.append(f"C {cx:.1f} {y0:.1f}, {cx:.1f} {y1:.1f}, {x1:.1f} {y1:.1f}")
    return " ".join(parts)


def render_activity_svg(user_data: dict) -> str:
    cc = user_data["contributionsCollection"]
    cal = cc["contributionCalendar"]
    total_contribs = int(cal["totalContributions"])
    total_prs = int(cc["totalPullRequestContributions"])
    all_weeks = cal["weeks"]

    all_days = [day for week in all_weeks for day in week["contributionDays"]]
    active_days = sum(1 for day in all_days if day["contributionCount"] > 0)

    # Last 24 weeks for the heatmap grid (24 columns x 7 rows, Sun..Sat)
    recent_weeks = all_weeks[-24:]
    cells: list[str] = []
    for col_idx, week in enumerate(recent_weeks):
        x = col_idx * 17
        for row_idx, day in enumerate(week["contributionDays"]):
            y = row_idx * 15.5
            level = day.get("contributionLevel", "NONE")
            color = LEVEL_COLORS.get(level, "#17231f")
            extra_cls = ""
            if level == "FOURTH_QUARTILE":
                extra_cls = ' class="ag-hot"' if (col_idx + row_idx) % 2 == 0 else ' class="ag-hot2"'
            title = f'{day["date"]}: {day["contributionCount"]} contributions'
            cells.append(
                f'      <rect x="{x}" y="{y:.1f}" width="12.5" height="12.5" rx="2.8" fill="{color}"{extra_cls}>'
                f"<title>{title}</title></rect>"
            )

    # Smooth 12-week weekly activity curve (sqrt scaling keeps subtle weeks readable next to spikes)
    trend_weeks = all_weeks[-12:]
    weekly_totals = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in trend_weeks]
    max_val = max(weekly_totals) if weekly_totals else 0

    x_start, x_end = 14.0, 324.0
    y_bottom, y_top = 121.0, 96.0
    step_x = (x_end - x_start) / max(len(weekly_totals) - 1, 1)

    pts: list[tuple[float, float]] = []
    for i, val in enumerate(weekly_totals):
        px = x_start + i * step_x
        if max_val <= 0:
            py = y_bottom
        else:
            norm = math.sqrt(val / max_val)
            py = y_bottom - norm * (y_bottom - y_top)
        pts.append((px, py))

    curve_d = build_smooth_path(pts)
    area_d = f"{curve_d} L {pts[-1][0]:.1f} 124 L {pts[0][0]:.1f} 124 Z"
    end_x, end_y = pts[-1]

    contrib_str = f"{total_contribs:,}"
    day_unit = "day" if active_days == 1 else "days"
    pr_label = f"{total_prs} PRs · 12w"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 222" width="880" height="222" role="img" aria-label="GitHub activity for {USERNAME}">
  <defs>
    <linearGradient id="ag-bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#111916"/>
      <stop offset="100%" stop-color="#0d1311"/>
    </linearGradient>
    <linearGradient id="ag-area" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#6ee7b7" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="#6ee7b7" stop-opacity="0"/>
    </linearGradient>
    <filter id="ag-glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>

  <style>
    .ag-mono {{ font-family: 'JetBrains Mono', 'SF Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    .ag-hot {{ animation: ag-glowpulse 2.8s ease-in-out infinite; }}
    .ag-hot2 {{ animation: ag-glowpulse 3.4s ease-in-out 1.1s infinite; }}
    @keyframes ag-glowpulse {{
      0%, 100% {{ opacity: 0.72; }}
      50% {{ opacity: 1; }}
    }}
  </style>

  <!-- Main Panel -->
  <rect x="2" y="10" width="876" height="202" rx="12" fill="url(#ag-bg)" stroke="#243a31" stroke-width="1.2"/>

  <!-- Header -->
  <text x="26" y="40" class="ag-mono" font-size="12" font-weight="700" fill="#6ee7b7" letter-spacing="1.4">ACTIVITY</text>
  <text x="854" y="40" text-anchor="end" class="ag-mono" font-size="11" fill="#8fffd0">{contrib_str} contributions · last year</text>
  <line x1="26" y1="52" x2="854" y2="52" stroke="#1f342b" stroke-width="1"/>

  <!-- Left: Live 24-Week Contribution Heatmap (Sun-Sat) -->
  <g transform="translate(34, 66)">
    <text x="0" y="25" class="ag-mono" font-size="9.5" fill="#5c796c">Mon</text>
    <text x="0" y="56" class="ag-mono" font-size="9.5" fill="#5c796c">Wed</text>
    <text x="0" y="87" class="ag-mono" font-size="9.5" fill="#5c796c">Fri</text>

    <g transform="translate(30, 0)">
{chr(10).join(cells)}
    </g>

    <!-- Legend -->
    <g transform="translate(302, 118)">
      <text x="0" y="10" class="ag-mono" font-size="9.5" fill="#638073">Less</text>
      <rect x="32" y="1" width="10" height="10" rx="2" fill="#17231f"/>
      <rect x="46" y="1" width="10" height="10" rx="2" fill="#214a3b"/>
      <rect x="60" y="1" width="10" height="10" rx="2" fill="#32735b"/>
      <rect x="74" y="1" width="10" height="10" rx="2" fill="#52c797"/>
      <rect x="88" y="1" width="10" height="10" rx="2" fill="#8fffd0"/>
      <text x="104" y="10" class="ag-mono" font-size="9.5" fill="#638073">More</text>
    </g>
  </g>

  <!-- Vertical Divider -->
  <line x1="494" y1="68" x2="494" y2="196" stroke="#1f342b" stroke-width="1"/>

  <!-- Right: Live Stats -->
  <g transform="translate(514, 68)">
    <rect x="0" y="0" width="162" height="58" rx="8" fill="#131e1a" stroke="#233a31" stroke-width="1"/>
    <text x="14" y="21" class="ag-mono" font-size="10" fill="#6c887b">LAST YEAR</text>
    <text x="14" y="44" class="ag-mono" font-size="17" font-weight="700" fill="#8fffd0">{contrib_str}</text>

    <rect x="176" y="0" width="164" height="58" rx="8" fill="#131e1a" stroke="#233a31" stroke-width="1"/>
    <text x="190" y="21" class="ag-mono" font-size="10" fill="#6c887b">ACTIVE DAYS</text>
    <text x="190" y="44" class="ag-mono" font-size="17" font-weight="700" fill="#e6f4ee">{active_days} {day_unit}</text>

    <!-- Bottom Weekly Trend Card -->
    <rect x="0" y="68" width="340" height="60" rx="8" fill="#131e1a" stroke="#233a31" stroke-width="1"/>
    <text x="14" y="85" class="ag-mono" font-size="10" fill="#6c887b">WEEKLY ACTIVITY</text>
    <text x="326" y="85" text-anchor="end" class="ag-mono" font-size="10.5" fill="#8fffd0">{pr_label}</text>
    <path d="{area_d}" fill="url(#ag-area)"/>
    <path d="{curve_d}" fill="none" stroke="#6ee7b7" stroke-width="1.8" stroke-linecap="round" filter="url(#ag-glow)"/>
    <circle cx="{end_x:.1f}" cy="{end_y:.1f}" r="3.2" fill="#8fffd0" filter="url(#ag-glow)"/>
  </g>
</svg>
"""


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        print("Error: GITHUB_TOKEN environment variable is required.", file=sys.stderr)
        return 1

    user_data = fetch_github_stats(token)

    # Update project star counts
    p1 = user_data.get("p1")
    p2 = user_data.get("p2")
    if p1 is not None:
        update_project_stars(REPOS[0]["svg"], int(p1["stargazerCount"]))
    if p2 is not None:
        update_project_stars(REPOS[1]["svg"], int(p2["stargazerCount"]))

    # Regenerate live activity heatmap & metrics
    activity_svg = render_activity_svg(user_data)
    (ASSETS / "activity-garden.svg").write_text(activity_svg, encoding="utf-8")

    print(
        f"Synced {USERNAME}: "
        f"{user_data['contributionsCollection']['contributionCalendar']['totalContributions']} contributions, "
        f"visualize-my-task={p1['stargazerCount'] if p1 else 'N/A'}★, "
        f"glass-note={p2['stargazerCount'] if p2 else 'N/A'}★"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

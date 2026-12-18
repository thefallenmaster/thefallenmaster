#!/usr/bin/env python3
"""Generate a custom cyber-blue SVG contribution graph for GitHub profile README.

Usage:
    # Live mode (used by GitHub Actions with GITHUB_TOKEN):
    GITHUB_TOKEN=ghp_... python3 scripts/generate_graph.py --username thefallenmaster

    # Preview mode (no token/network needed):
    python3 scripts/generate_graph.py --demo
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Dict, List, Tuple

GRAPHQL_URL = "https://api.github.com/graphql"
QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            weekday
          }
        }
      }
    }
  }
}
"""


def fetch_github_contributions(username: str, token: str) -> Tuple[List[Dict], int]:
    """Fetch the last 365 days of contributions via GitHub GraphQL API."""
    today = dt.datetime.now(dt.timezone.utc).date()
    start = today - dt.timedelta(days=364)
    payload = json.dumps(
        {
            "query": QUERY,
            "variables": {
                "login": username,
                "from": f"{start.isoformat()}T00:00:00Z",
                "to": f"{today.isoformat()}T23:59:59Z",
            },
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "contribution-graph-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")

    calendar = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    days: List[Dict] = []
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            days.append(
                {
                    "date": day["date"],
                    "count": int(day["contributionCount"]),
                }
            )
    return days, int(calendar["totalContributions"])


def generate_demo_days() -> Tuple[List[Dict], int]:
    """Generate deterministic preview data for local rendering."""
    today = dt.date.today()
    days: List[Dict] = []
    total = 0
    for i in range(365):
        d = today - dt.timedelta(days=364 - i)
        wave = (
            3.2
            + 2.4 * math.sin(i / 18.0)
            + 1.9 * math.sin(i / 7.3 + 1.2)
            + 1.5 * math.cos(i / 31.0 - 0.5)
        )
        burst = 6 if (i % 41 in (0, 1)) else 0
        count = max(0, int(round(wave + burst)))
        if i % 9 == 0:
            count = 0
        days.append({"date": d.isoformat(), "count": count})
        total += count
    return days, total


def compute_stats(days: List[Dict]) -> Dict[str, int]:
    """Compute streak, active days, and best single day."""
    active_days = sum(1 for d in days if d["count"] > 0)
    best_day = max((d["count"] for d in days), default=0)

    current_streak = 0
    for d in reversed(days):
        if d["count"] > 0:
            current_streak += 1
        elif current_streak > 0:
            break
        elif d is not days[-1]:
            break

    longest_streak = 0
    run = 0
    for d in days:
        if d["count"] > 0:
            run += 1
            if run > longest_streak:
                longest_streak = run
        else:
            run = 0

    return {
        "active_days": active_days,
        "best_day": best_day,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
    }


def smooth_path(points: List[Tuple[float, float]]) -> str:
    """Build a smooth cubic Bezier SVG path using Catmull-Rom tangents."""
    if not points:
        return ""
    if len(points) == 1:
        x, y = points[0]
        return f"M {x:.2f} {y:.2f}"

    d = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    tension = 0.22
    for i in range(len(points) - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[i + 2] if i + 2 < len(points) else p2

        c1x = p1[0] + (p2[0] - p0[0]) * tension
        c1y = p1[1] + (p2[1] - p0[1]) * tension
        c2x = p2[0] - (p3[0] - p1[0]) * tension
        c2y = p2[1] - (p3[1] - p1[1]) * tension
        d.append(f"C {c1x:.2f} {c1y:.2f}, {c2x:.2f} {c2y:.2f}, {p2[0]:.2f} {p2[1]:.2f}")
    return " ".join(d)


def level_color(count: int, max_val: int) -> str:
    """Map contribution count to obsidian -> electric blue heat color."""
    if count <= 0 or max_val <= 0:
        return "#1c212b"
    ratio = count / max_val
    if ratio < 0.22:
        return "#112b4a"
    if ratio < 0.45:
        return "#174b82"
    if ratio < 0.72:
        return "#0ea5e9"
    return "#38bdf8"


def render_svg(
    username: str,
    days: List[Dict],
    total: int,
    demo: bool = False,
) -> str:
    """Render the custom cyber-blue telemetry SVG."""
    width, height = 900, 320
    pad_l, pad_r = 46, 36
    chart_top, chart_bottom = 104, 214
    chart_w = width - pad_l - pad_r
    chart_h = chart_bottom - chart_top

    # Recent 30 days for the main smooth pulse waveform
    recent = days[-30:] if len(days) >= 30 else days
    max_recent = max((d["count"] for d in recent), default=1)
    scale_max = max(max_recent, 4)

    points: List[Tuple[float, float]] = []
    n = len(recent)
    for i, d in enumerate(recent):
        x = pad_l + (chart_w * i / max(n - 1, 1))
        y = chart_bottom - (d["count"] / scale_max) * chart_h
        points.append((x, y))

    line_d = smooth_path(points)
    area_d = (
        f"{line_d} L {points[-1][0]:.2f} {chart_bottom:.2f} "
        f"L {points[0][0]:.2f} {chart_bottom:.2f} Z"
    )

    stats = compute_stats(days)
    handle = username.upper()

    # Horizontal gridlines + Y labels
    grid_svg = []
    for step in range(4):
        frac = step / 3
        y = chart_bottom - frac * chart_h
        val = int(round(frac * scale_max))
        grid_svg.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" '
            f'stroke="#232938" stroke-width="1" stroke-dasharray="3 5" />'
        )
        grid_svg.append(
            f'<text x="{pad_l - 10}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="#6e7681" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="10">{val}</text>'
        )

    # Highlight top peak and latest point
    peak_idx = max(range(len(recent)), key=lambda i: recent[i]["count"])
    px, py = points[peak_idx]
    lx, ly = points[-1]

    # X-axis tick labels (start, mid, end of 30-day window)
    x_labels_svg = []
    for idx in (0, len(recent) // 2, len(recent) - 1):
        label_date = dt.date.fromisoformat(recent[idx]["date"]).strftime("%b %d")
        anchor = "start" if idx == 0 else ("end" if idx == len(recent) - 1 else "middle")
        x_labels_svg.append(
            f'<text x="{points[idx][0]:.1f}" y="{chart_bottom + 18}" text-anchor="{anchor}" '
            f'fill="#6e7681" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="10">{label_date}</text>'
        )

    # Weekly barcode heatmap (last 52 weeks)
    weekly_totals: List[int] = []
    for i in range(0, len(days), 7):
        chunk = days[i : i + 7]
        weekly_totals.append(sum(c["count"] for c in chunk))
    weekly_totals = weekly_totals[-52:]
    max_week = max(weekly_totals, default=1)

    bar_y_base = 286
    bar_max_h = 26
    gap = 4
    bar_w = (chart_w - gap * (len(weekly_totals) - 1)) / max(len(weekly_totals), 1)
    bars_svg = []
    for i, wcount in enumerate(weekly_totals):
        bx = pad_l + i * (bar_w + gap)
        bh = 4 if wcount == 0 else max(6, (wcount / max(max_week, 1)) * bar_max_h)
        by = bar_y_base - bh
        color = level_color(wcount, max_week)
        bars_svg.append(
            f'<rect x="{bx:.2f}" y="{by:.2f}" width="{bar_w:.2f}" height="{bh:.2f}" '
            f'rx="2" fill="{color}" />'
        )

    badge_text = "PREVIEW DATA · RUN ACTION FOR LIVE SYNC" if demo else "LIVE GITHUB TELEMETRY · 365D"
    stat_items = [
        ("TOTAL", str(total)),
        ("STREAK", f"{stats['current_streak']}d"),
        ("BEST DAY", str(stats["best_day"])),
        ("ACTIVE", f"{stats['active_days']}d"),
    ]

    pills_svg = []
    pill_w = 96
    pill_gap = 10
    start_x = width - pad_r - (len(stat_items) * pill_w + (len(stat_items) - 1) * pill_gap)
    for i, (label, value) in enumerate(stat_items):
        sx = start_x + i * (pill_w + pill_gap)
        pills_svg.append(
            f'<g transform="translate({sx}, 28)">'
            f'<rect width="{pill_w}" height="46" rx="8" fill="#131823" stroke="#252c3b" stroke-width="1"/>'
            f'<text x="12" y="18" fill="#7d8590" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9" letter-spacing="1.2">{label}</text>'
            f'<text x="12" y="36" fill="#f0f6fc" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="16" font-weight="700">{value}</text>'
            f"</g>"
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="{username}'s Contribution Activity Graph">
  <defs>
    <linearGradient id="bgGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0d1117"/>
      <stop offset="100%" stop-color="#111622"/>
    </linearGradient>
    <linearGradient id="topAccent" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#0ea5e9" stop-opacity="0"/>
      <stop offset="35%" stop-color="#0ea5e9"/>
      <stop offset="65%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#0ea5e9" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0ea5e9" stop-opacity="0.42"/>
      <stop offset="75%" stop-color="#0ea5e9" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#0ea5e9" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="lineGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#2563eb"/>
      <stop offset="50%" stop-color="#0ea5e9"/>
      <stop offset="100%" stop-color="#38bdf8"/>
    </linearGradient>
    <filter id="glow" x="-20%" y="-40%" width="140%" height="180%">
      <feGaussianBlur stdDeviation="3.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <style>
      @keyframes pulse {{
        0%, 100% {{ r: 6; opacity: 0.75; }}
        50% {{ r: 12; opacity: 0; }}
      }}
      .pulse-ring {{
        animation: pulse 2.2s ease-out infinite;
      }}
    </style>
  </defs>

  <!-- Card frame -->
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" fill="url(#bgGrad)" stroke="#242b3a" stroke-width="1"/>
  <rect x="18" y="0.5" width="{width - 36}" height="2.5" rx="1.25" fill="url(#topAccent)"/>

  <!-- Header -->
  <circle cx="34" cy="40" r="4" fill="#38bdf8"/>
  <text x="46" y="44" fill="#f0f6fc" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-size="17" font-weight="700" letter-spacing="0.4">{handle} <tspan fill="#38bdf8">//</tspan> ACTIVITY</text>
  <text x="30" y="66" fill="#7d8590" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" letter-spacing="1.4">{badge_text}</text>

  <!-- Stat pills -->
  {"".join(pills_svg)}

  <!-- Subtle section divider -->
  <line x1="{pad_l}" y1="88" x2="{width - pad_r}" y2="88" stroke="#1e2432" stroke-width="1"/>

  <!-- Gridlines -->
  {"".join(grid_svg)}

  <!-- Area & waveform -->
  <path d="{area_d}" fill="url(#areaGrad)"/>
  <path d="{line_d}" fill="none" stroke="url(#lineGrad)" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" filter="url(#glow)"/>

  <!-- Peak marker -->
  <line x1="{px:.2f}" y1="{py:.2f}" x2="{px:.2f}" y2="{chart_bottom:.2f}" stroke="#0ea5e9" stroke-opacity="0.35" stroke-width="1" stroke-dasharray="2 3"/>
  <circle cx="{px:.2f}" cy="{py:.2f}" r="4.2" fill="#0d1117" stroke="#38bdf8" stroke-width="2"/>
  <text x="{px:.2f}" y="{max(py - 10, 99):.2f}" text-anchor="middle" fill="#7dd3fc" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5" font-weight="600">PEAK {recent[peak_idx]["count"]}</text>

  <!-- Live pulse on latest day -->
  <circle cx="{lx:.2f}" cy="{ly:.2f}" r="6" fill="none" stroke="#38bdf8" stroke-width="1.5" class="pulse-ring"/>
  <circle cx="{lx:.2f}" cy="{ly:.2f}" r="4" fill="#38bdf8" stroke="#0d1117" stroke-width="1.5"/>

  <!-- X labels -->
  {"".join(x_labels_svg)}

  <!-- Weekly intensity barcode -->
  <text x="{pad_l}" y="253" fill="#7d8590" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5" letter-spacing="1.2">52-WEEK INTENSITY SPECTRUM</text>
  <text x="{width - pad_r}" y="253" text-anchor="end" fill="#6e7681" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9">LESS</text>
  <rect x="{width - pad_r - 68}" y="246" width="7" height="7" rx="1.5" fill="#1c212b"/>
  <rect x="{width - pad_r - 58}" y="246" width="7" height="7" rx="1.5" fill="#112b4a"/>
  <rect x="{width - pad_r - 48}" y="246" width="7" height="7" rx="1.5" fill="#174b82"/>
  <rect x="{width - pad_r - 38}" y="246" width="7" height="7" rx="1.5" fill="#0ea5e9"/>
  <rect x="{width - pad_r - 28}" y="246" width="7" height="7" rx="1.5" fill="#38bdf8" opacity="0.95"/>
  {"".join(bars_svg)}

  <!-- Footer -->
  <text x="{width - pad_r}" y="305" text-anchor="end" fill="#484f58" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9">github.com/{username}</text>
</svg>
"""
    return svg


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate custom SVG contribution graph.")
    parser.add_argument(
        "--username",
        default=os.environ.get("GITHUB_REPOSITORY_OWNER", "thefallenmaster"),
        help="GitHub username",
    )
    parser.add_argument(
        "--output",
        default="assets/contribution-graph.svg",
        help="Output SVG path",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Generate using deterministic preview data instead of calling GitHub API",
    )
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if args.demo or not token:
        if not args.demo and not token:
            print("No GITHUB_TOKEN set; generating preview SVG.", file=sys.stderr)
        days, total = generate_demo_days()
        demo_mode = True
    else:
        days, total = fetch_github_contributions(args.username, token)
        demo_mode = False

    svg = render_svg(args.username, days, total, demo=demo_mode)
    out_path = pathlib.Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    print(f"Wrote {out_path} ({len(days)} days, {total} contributions, demo={demo_mode})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

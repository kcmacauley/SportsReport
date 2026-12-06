from __future__ import annotations

import html
from datetime import date
from zoneinfo import ZoneInfo

from .classification import classify_broadcasts
from .config import AppConfig
from .models import Game


def _game_rows(games: tuple[Game, ...], config: AppConfig):
    zone = ZoneInfo(config.timezone)
    for game in sorted(games, key=lambda item: (item.start_time, item.team, item.opponent)):
        yield (
            game,
            game.start_time.astimezone(zone),
            classify_broadcasts(
                game.broadcasters,
                config,
                league=game.league,
                provider_team_id=game.provider_team_id,
                local_listing_confirmed=game.local_listing_confirmed,
            ),
        )


def _grouped_rows(games: tuple[Game, ...], config: AppConfig):
    rows = tuple(_game_rows(games, config))
    return (
        tuple(row for row in rows if any(item.watchable for item in row[2])),
        tuple(row for row in rows if not any(item.watchable for item in row[2])),
    )


def render_text(games: tuple[Game, ...], config: AppConfig, start: date, end: date) -> str:
    lines = [f"Sports TV schedule: {start:%b %-d}–{end:%b %-d, %Y}", ""]
    available, unavailable = _grouped_rows(games, config)
    groups = (
        ("AVAILABLE WITH YOUR SERVICES", available),
        ("NOT AVAILABLE LOCALLY / ADDITIONAL SERVICE / TBD", unavailable),
    )
    for heading, rows in groups:
        if not rows:
            continue
        lines.extend([heading, "=" * len(heading), ""])
        current_day: date | None = None
        for game, local_time, broadcasts in rows:
            if local_time.date() != current_day:
                current_day = local_time.date()
                lines.extend([f"{local_time:%A, %B %-d}", "-" * 24])
            venue = "vs." if game.home_away == "home" else "at"
            channels = "; ".join(f"{item.name} [{item.availability}]" for item in broadcasts)
            lines.append(f"{local_time:%-I:%M %p} — {game.team} {venue} {game.opponent}")
            lines.append(f"  {channels} | {game.status}")
            lines.append(f"  {game.source_url}")
            lines.append("")
    lines.extend(["", "Local TV listings data provided by TV Media: https://www.tvmedia.ca"])
    return "\n".join(lines).rstrip() + "\n"


def render_html(games: tuple[Game, ...], config: AppConfig, start: date, end: date) -> str:
    sections: list[str] = []
    available, unavailable = _grouped_rows(games, config)
    groups = (
        ("Available with your services", available, "#166534"),
        ("Not available locally, additional service, or TBD", unavailable, "#9a3412"),
    )
    for heading, rows, color in groups:
        if not rows:
            continue
        sections.append(f'<h2 style="margin:28px 0 8px;color:{color}">{html.escape(heading)}</h2>')
        current_day: date | None = None
        open_table = False
        for game, local_time, broadcasts in rows:
            if local_time.date() != current_day:
                if open_table:
                    sections.append("</table>")
                current_day = local_time.date()
                sections.append(
                    f'<h3 style="margin:20px 0 6px;color:#172554">{html.escape(local_time.strftime("%A, %B %-d"))}</h3>'
                    '<table role="presentation" style="width:100%;border-collapse:collapse">'
                )
                open_table = True
            venue = "vs." if game.home_away == "home" else "at"
            badges = " ".join(
                f'<span style="display:inline-block;margin:2px;padding:3px 7px;background:#e2e8f0;border-radius:10px">'
                f"{html.escape(item.name)} · {html.escape(str(item.availability))}</span>"
                for item in broadcasts
            )
            title = f"{game.team} {venue} {game.opponent}"
            sections.append(
                '<tr><td style="padding:12px;border-bottom:1px solid #cbd5e1;vertical-align:top;width:88px">'
                f'<strong>{html.escape(local_time.strftime("%-I:%M %p"))}</strong></td>'
                '<td style="padding:12px;border-bottom:1px solid #cbd5e1">'
                f'<a href="{html.escape(game.source_url, quote=True)}" style="color:#1d4ed8;text-decoration:none"><strong>{html.escape(title)}</strong></a>'
                f'<div style="margin-top:6px">{badges}</div>'
                f'<div style="margin-top:5px;color:#64748b;font-size:13px">{html.escape(game.status)}</div></td></tr>'
            )
        if open_table:
            sections.append("</table>")
    return (
        '<!doctype html><html><body style="margin:0;background:#f8fafc;font-family:Arial,sans-serif;color:#0f172a">'
        '<div style="max-width:720px;margin:auto;padding:24px">'
        f'<h1 style="margin:0">Sports TV schedule</h1><p style="color:#475569">{start:%B %-d} through {end:%B %-d, %Y}</p>'
        + "".join(sections)
        + '<p style="margin-top:28px;color:#64748b;font-size:12px">Broadcast assignments can change. Run the workflow manually for a refreshed digest.<br>'
        '<a href="https://www.tvmedia.ca">Local TV listings data provided by TV Media</a>.</p>'
        "</div></body></html>"
    )

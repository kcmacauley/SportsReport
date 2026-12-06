from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .app import fetch_games
from .config import ConfigError, load_config
from .mail import MailConfigError, send_gmail
from .providers.base import ProviderError
from .providers.tvmedia import TvMediaProvider
from .render import render_html, render_text


def load_local_env(path: Path = Path(".env")) -> None:
    """Load simple KEY=VALUE entries for local use without overriding real env vars."""
    if not path.is_file():
        return
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise MailConfigError(f"Invalid .env entry on line {line_number}; expected KEY=VALUE")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if value[:1] == value[-1:] and value[:1] in {'"', "'"}:
            value = value[1:-1]
        if not key:
            raise MailConfigError(f"Invalid empty key in .env on line {line_number}")
        os.environ.setdefault(key, value)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Email a weekly sports TV schedule")
    parser.add_argument("--config", default="config.json", help="configuration JSON path")
    parser.add_argument("--dry-run", action="store_true", help="print email instead of sending")
    parser.add_argument("--validate-config", action="store_true", help="validate configuration and exit")
    parser.add_argument("--start-date", type=date.fromisoformat, help="first local calendar date (YYYY-MM-DD)")
    parser.add_argument(
        "--list-lineups",
        action="store_true",
        help="list TV Media lineups available for HOME_ZIP and exit",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        load_local_env()
        config = load_config(Path(args.config))
        if args.validate_config:
            print(f"Configuration valid: {len(config.enabled_teams)} enabled teams")
            return 0
        tvmedia = TvMediaProvider.from_env()
        if args.list_lineups:
            print("ID\tTYPE\tPROVIDER / LINEUP")
            for lineup in tvmedia.lineups():
                print(f"{lineup.lineup_id}\t{lineup.lineup_type}\t{lineup.provider} / {lineup.name}")
            return 0
        start = args.start_date or datetime.now(ZoneInfo(config.timezone)).date()
        end = start + timedelta(days=config.look_ahead_days - 1)
        games = fetch_games(config, start)
        games = tvmedia.enrich(games, config.enabled_teams)
        if not games:
            print(f"No configured-team games found from {start} through {end}; email skipped.")
            return 0
        text_body = render_text(games, config, start, end)
        html_body = render_html(games, config, start, end)
        if args.dry_run:
            print(text_body)
            return 0
        subject = f"Sports on TV: {start:%b %-d}–{end:%b %-d} ({len(games)} games)"
        send_gmail(subject, text_body, html_body)
        print(f"Sent {len(games)} games to {len(os.environ.get('EMAIL_TO', '').split(','))} recipient(s).")
        return 0
    except (ConfigError, ProviderError, MailConfigError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

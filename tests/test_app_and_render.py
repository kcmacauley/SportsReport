from __future__ import annotations

import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from sports_tv_digest.app import fetch_games
from sports_tv_digest.config import load_config
from sports_tv_digest.models import Game
from sports_tv_digest.providers.base import ProviderError, ProviderNetworkError
from sports_tv_digest.render import render_html, render_text


ROOT = Path(__file__).parents[1]


class FakeProvider:
    def __init__(self, fail: bool = False):
        self.calls: list[tuple[str, date]] = []
        self.fail = fail

    def fetch_date(self, league: str, day: date):
        self.calls.append((league, day))
        if self.fail and league == "football/nfl":
            raise ProviderNetworkError("test outage")
        if league == "football/nfl" and day == date(2026, 12, 6):
            return (
                Game(
                    "Provider's Patriots",
                    "New York Jets <script>",
                    datetime(2026, 12, 7, 1, 20, tzinfo=timezone.utc),
                    "home",
                    "Scheduled",
                    ("NBC", "Peacock", "New Channel"),
                    "https://example.com/?a=1&b=2",
                    "event-1",
                    "17",
                    league,
                ),
            )
        return ()


class AppTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "config.json")

    def test_deduplicates_requests_by_league_and_date(self):
        provider = FakeProvider()
        games = fetch_games(self.config, date(2026, 12, 6), provider=provider)
        distinct_leagues = {team.league for team in self.config.enabled_teams}
        self.assertEqual(len(provider.calls), len(distinct_leagues) * self.config.look_ahead_days)
        self.assertEqual(len(set(provider.calls)), len(provider.calls))
        self.assertEqual(games[0].team, "New England Patriots")

    def test_one_failed_feed_prevents_partial_result(self):
        with self.assertRaisesRegex(ProviderError, "One or more schedule feeds failed"):
            fetch_games(self.config, date(2026, 12, 6), provider=FakeProvider(fail=True))

    def test_rendering_escapes_html_and_has_text_fallback(self):
        games = fetch_games(self.config, date(2026, 12, 6), provider=FakeProvider())
        text = render_text(games, self.config, date(2026, 12, 6), date(2026, 12, 13))
        rendered_html = render_html(games, self.config, date(2026, 12, 6), date(2026, 12, 13))
        self.assertIn("Peacock [Streaming]", text)
        self.assertNotIn("New Channel", text)
        self.assertNotIn("<script>", rendered_html)
        self.assertIn("&lt;script&gt;", rendered_html)
        self.assertIn("a=1&amp;b=2", rendered_html)


if __name__ == "__main__":
    unittest.main()

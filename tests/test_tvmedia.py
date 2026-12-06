from __future__ import annotations

import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from sports_tv_digest.config import load_config
from sports_tv_digest.models import Game
from sports_tv_digest.providers.tvmedia import Lineup, Listing, TvMediaProvider


ROOT = Path(__file__).parents[1]


class FakeTvMedia(TvMediaProvider):
    def __init__(self):
        super().__init__("key", "49858")
        self.listing_calls = 0

    def lineups(self):
        return (
            Lineup("ota-1", "Broadcast - Green Bay", "OTA", "Local Broadcast"),
            Lineup("yt-1", "YouTube TV - Green Bay", "IPTV", "YouTube TV"),
        )

    def listings(self, lineup_id, start, end):
        self.listing_calls += 1
        if lineup_id == "ota-1":
            return (
                Listing(
                    datetime(2026, 12, 6, 21, 25, tzinfo=timezone.utc),
                    "Green Bay Packers",
                    "Chicago Bears",
                    "NFL Football",
                    "WFRV",
                ),
            )
        return ()


class TvMediaTests(unittest.TestCase):
    def test_auto_selects_ota_and_youtube_tv(self):
        with patch.dict(os.environ, {}, clear=True):
            selected = FakeTvMedia().selected_lineups()
        self.assertEqual([lineup.lineup_id for lineup in selected], ["ota-1", "yt-1"])

    def test_enriches_games_from_zip_specific_listing(self):
        config = load_config(ROOT / "config.json")
        games = (
            Game(
                "Green Bay Packers", "Chicago Bears",
                datetime(2026, 12, 6, 21, 25, tzinfo=timezone.utc), "home", "Scheduled",
                ("CBS",), "source", "1", "9", "football/nfl",
            ),
            Game(
                "New England Patriots", "Buffalo Bills",
                datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc), "home", "Scheduled",
                ("CBS",), "source", "2", "17", "football/nfl",
            ),
        )
        with patch.dict(os.environ, {}, clear=True):
            enriched = FakeTvMedia().enrich(games, config.enabled_teams)
        self.assertTrue(enriched[0].local_listing_confirmed)
        self.assertFalse(enriched[1].local_listing_confirmed)


if __name__ == "__main__":
    unittest.main()

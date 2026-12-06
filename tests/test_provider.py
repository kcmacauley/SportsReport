from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from sports_tv_digest.providers.base import ProviderSchemaError
from sports_tv_digest.providers.espn import EspnProvider


FIXTURES = Path(__file__).parent / "fixtures"


class EspnParserTests(unittest.TestCase):
    def fixture(self, name: str):
        return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

    def test_normalizes_both_teams_and_ignores_additive_fields(self):
        games = EspnProvider.parse(self.fixture("espn_normal.json"), "football/nfl", "source")
        self.assertEqual(len(games), 2)
        patriots = next(game for game in games if game.provider_team_id == "17")
        self.assertEqual(patriots.opponent, "Green Bay Packers")
        self.assertEqual(patriots.broadcasters, ("NBC", "Peacock"))
        self.assertEqual(patriots.home_away, "away")

    def test_null_optional_broadcast_and_status_are_tolerated(self):
        games = EspnProvider.parse(
            self.fixture("espn_missing_broadcasts.json"), "basketball/mens-college-basketball", "source"
        )
        self.assertEqual(games[0].broadcasters, ())
        self.assertEqual(games[0].status, "Scheduled")

    def test_missing_event_id_reports_json_path(self):
        payload = self.fixture("espn_normal.json")
        del payload["events"][0]["id"]
        with self.assertRaisesRegex(ProviderSchemaError, r"\$\.events\[0\]\.id"):
            EspnProvider.parse(payload, "football/nfl", "source")

    def test_missing_events_is_not_mistaken_for_empty_schedule(self):
        with self.assertRaisesRegex(ProviderSchemaError, r"\$\.events"):
            EspnProvider.parse({}, "football/nfl", "source")

    def test_empty_events_is_valid(self):
        self.assertEqual(EspnProvider.parse({"events": []}, "football/nfl", "source"), ())

    def test_root_schema_change_writes_diagnostic(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def read(self):
                return b"[]"

        with tempfile.TemporaryDirectory() as directory:
            provider = EspnProvider(diagnostics_dir=directory, opener=lambda *args, **kwargs: Response())
            with self.assertRaisesRegex(ProviderSchemaError, "root must be an object"):
                provider.fetch_date("football/nfl", date(2026, 12, 6))
            diagnostics = list(Path(directory).glob("*.txt"))
            self.assertEqual(len(diagnostics), 1)
            self.assertEqual(diagnostics[0].read_text(), "[]")


if __name__ == "__main__":
    unittest.main()

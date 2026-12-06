from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from sports_tv_digest.classification import classify_broadcasts
from sports_tv_digest.config import ConfigError, load_config
from sports_tv_digest.models import Availability


ROOT = Path(__file__).parents[1]


class ConfigTests(unittest.TestCase):
    def test_project_config_has_all_initial_teams(self):
        config = load_config(ROOT / "config.json")
        self.assertEqual(len(config.enabled_teams), 10)
        self.assertEqual(len({team.name for team in config.enabled_teams}), 10)

    def test_duplicate_team_identity_is_rejected(self):
        raw = json.loads((ROOT / "config.json").read_text())
        raw["teams"].append(dict(raw["teams"][0], name="Duplicate"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(raw))
            with self.assertRaisesRegex(ConfigError, "Duplicate provider team identity"):
                load_config(path)

    def test_classifies_alias_streaming_and_hides_unknown_channels(self):
        config = load_config(ROOT / "config.json")
        broadcasts = classify_broadcasts(("Fox", "Amazon Prime", "Mystery Sports"), config)
        self.assertEqual([item.name for item in broadcasts], ["FOX", "Prime Video"])
        self.assertEqual(
            [item.availability for item in broadcasts],
            [Availability.ANTENNA, Availability.STREAMING],
        )
        self.assertEqual(classify_broadcasts((), config)[0].availability, Availability.TBD)
        self.assertEqual(
            classify_broadcasts(("Mystery Sports",), config)[0].availability,
            Availability.TBD,
        )

    def test_local_nfl_and_subscription_access_rules(self):
        config = load_config(ROOT / "config.json")
        patriots_cbs = classify_broadcasts(
            ("CBS",), config, league="football/nfl", provider_team_id="17"
        )
        packers_cbs = classify_broadcasts(
            ("CBS",), config, league="football/nfl", provider_team_id="9"
        )
        big_ten_plus = classify_broadcasts(
            ("B1G+",), config, league="hockey/mens-college-hockey", provider_team_id="275"
        )
        self.assertEqual(patriots_cbs[0].availability, Availability.UNAVAILABLE)
        self.assertEqual(packers_cbs[0].availability, Availability.ANTENNA)
        self.assertEqual(big_ten_plus[0].availability, Availability.UNAVAILABLE)

    def test_tvmedia_absence_overrides_linear_network_category(self):
        config = load_config(ROOT / "config.json")
        result = classify_broadcasts(
            ("CBS",),
            config,
            league="football/nfl",
            provider_team_id="9",
            local_listing_confirmed=False,
        )
        self.assertEqual(result[0].availability, Availability.UNAVAILABLE)


if __name__ == "__main__":
    unittest.main()

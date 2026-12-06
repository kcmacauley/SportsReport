from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ConfigError(ValueError):
    """Raised when configuration is incomplete or inconsistent."""


LEAGUE_RE = re.compile(r"^[a-z0-9-]+/[a-z0-9.-]+$")


@dataclass(frozen=True, slots=True)
class TeamConfig:
    name: str
    sport: str
    league: str
    provider: str
    provider_team_id: str
    aliases: tuple[str, ...] = ()
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class AppConfig:
    timezone: str
    look_ahead_days: int
    teams: tuple[TeamConfig, ...]
    channel_aliases: dict[str, str]
    channel_categories: dict[str, frozenset[str]]
    unavailable_channels: frozenset[str]
    local_channel_team_ids: dict[str, dict[str, frozenset[str]]]

    @property
    def enabled_teams(self) -> tuple[TeamConfig, ...]:
        return tuple(team for team in self.teams if team.enabled)


def _require_string(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path} must be a non-empty string")
    return value.strip()


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path)
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"Configuration file not found: {config_path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON at {exc.lineno}:{exc.colno}: {exc.msg}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("Configuration root must be an object")

    timezone = _require_string(raw.get("timezone"), "timezone")
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise ConfigError(f"Unknown timezone: {timezone}") from exc
    look_ahead = raw.get("look_ahead_days")
    if not isinstance(look_ahead, int) or not 1 <= look_ahead <= 31:
        raise ConfigError("look_ahead_days must be an integer from 1 through 31")

    team_rows = raw.get("teams")
    if not isinstance(team_rows, list) or not team_rows:
        raise ConfigError("teams must be a non-empty array")
    teams: list[TeamConfig] = []
    identities: set[tuple[str, str, str]] = set()
    names: set[str] = set()
    for index, row in enumerate(team_rows):
        path_prefix = f"teams[{index}]"
        if not isinstance(row, dict):
            raise ConfigError(f"{path_prefix} must be an object")
        team = TeamConfig(
            name=_require_string(row.get("name"), f"{path_prefix}.name"),
            sport=_require_string(row.get("sport"), f"{path_prefix}.sport"),
            league=_require_string(row.get("league"), f"{path_prefix}.league"),
            provider=_require_string(row.get("provider"), f"{path_prefix}.provider"),
            provider_team_id=_require_string(
                row.get("provider_team_id"), f"{path_prefix}.provider_team_id"
            ),
            aliases=tuple(row.get("aliases", [])),
            enabled=row.get("enabled", True),
        )
        if team.provider != "espn":
            raise ConfigError(f"{path_prefix}.provider is unsupported: {team.provider}")
        if not LEAGUE_RE.fullmatch(team.league):
            raise ConfigError(
                f"{path_prefix}.league must look like 'sport/league' using lowercase URL-safe text"
            )
        if not isinstance(team.enabled, bool):
            raise ConfigError(f"{path_prefix}.enabled must be true or false")
        if not all(isinstance(alias, str) and alias.strip() for alias in team.aliases):
            raise ConfigError(f"{path_prefix}.aliases must contain non-empty strings")
        identity = (team.provider, team.league, team.provider_team_id)
        if identity in identities:
            raise ConfigError(f"Duplicate provider team identity at {path_prefix}: {identity}")
        if team.name.casefold() in names:
            raise ConfigError(f"Duplicate team name at {path_prefix}: {team.name}")
        identities.add(identity)
        names.add(team.name.casefold())
        teams.append(team)

    raw_aliases = raw.get("channel_aliases", {})
    if not isinstance(raw_aliases, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in raw_aliases.items()
    ):
        raise ConfigError("channel_aliases must be an object of string-to-string entries")
    aliases = {key.casefold().strip(): value.strip() for key, value in raw_aliases.items()}

    required_categories = {"antenna", "youtube_tv", "streaming", "regional"}
    raw_categories = raw.get("channel_categories")
    if not isinstance(raw_categories, dict):
        raise ConfigError("channel_categories must be an object")
    if missing := required_categories - raw_categories.keys():
        raise ConfigError(f"channel_categories is missing: {', '.join(sorted(missing))}")
    categories: dict[str, frozenset[str]] = {}
    for category, values in raw_categories.items():
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value.strip() for value in values
        ):
            raise ConfigError(f"channel_categories.{category} must be an array of strings")
        categories[category] = frozenset(value.casefold().strip() for value in values)

    raw_unavailable = raw.get("unavailable_channels", [])
    if not isinstance(raw_unavailable, list) or not all(
        isinstance(value, str) and value.strip() for value in raw_unavailable
    ):
        raise ConfigError("unavailable_channels must be an array of strings")
    unavailable = frozenset(value.casefold().strip() for value in raw_unavailable)

    raw_local_rules = raw.get("local_channel_team_ids", {})
    if not isinstance(raw_local_rules, dict):
        raise ConfigError("local_channel_team_ids must be an object")
    local_rules: dict[str, dict[str, frozenset[str]]] = {}
    for league, channel_rules in raw_local_rules.items():
        if not LEAGUE_RE.fullmatch(league) or not isinstance(channel_rules, dict):
            raise ConfigError(f"Invalid local channel league rule: {league}")
        local_rules[league] = {}
        for channel, team_ids in channel_rules.items():
            if not isinstance(team_ids, list) or not all(isinstance(value, str) for value in team_ids):
                raise ConfigError(f"local_channel_team_ids.{league}.{channel} must be an array of IDs")
            local_rules[league][channel.casefold().strip()] = frozenset(team_ids)

    return AppConfig(
        timezone,
        look_ahead,
        tuple(teams),
        aliases,
        categories,
        unavailable,
        local_rules,
    )

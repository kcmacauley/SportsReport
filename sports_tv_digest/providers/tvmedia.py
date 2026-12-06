from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..config import TeamConfig
from ..models import Game
from .base import ProviderNetworkError, ProviderSchemaError


@dataclass(frozen=True, slots=True)
class Lineup:
    lineup_id: str
    name: str
    lineup_type: str
    provider: str


@dataclass(frozen=True, slots=True)
class Listing:
    start_time: datetime
    team1: str
    team2: str
    show_name: str
    callsign: str


class TvMediaProvider:
    """ZIP-specific linear TV availability from TV Media API v4."""

    BASE_URL = "https://api.tvmedia.ca/tv/v4"

    def __init__(
        self,
        api_key: str,
        postal_code: str,
        *,
        timeout: float = 20.0,
        attempts: int = 3,
        opener: Callable[..., Any] = urllib.request.urlopen,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if not api_key.strip():
            raise ValueError("TVMEDIA_API_KEY is empty")
        if not postal_code.strip():
            raise ValueError("HOME_ZIP is empty")
        self.api_key = api_key.strip()
        self.postal_code = postal_code.strip()
        self.timeout = timeout
        self.attempts = attempts
        self._opener = opener
        self._sleeper = sleeper

    @classmethod
    def from_env(cls) -> "TvMediaProvider":
        key = os.environ.get("TVMEDIA_API_KEY", "").strip()
        postal_code = os.environ.get("HOME_ZIP", "").strip()
        if not key:
            raise ValueError("TVMEDIA_API_KEY is required; add it to .env or GitHub Actions secrets")
        if not postal_code:
            raise ValueError("HOME_ZIP is required for TV Media lineup lookup")
        return cls(key, postal_code)

    def _get(self, path: str, params: dict[str, str]) -> Any:
        safe_params = dict(params, api_key=self.api_key)
        url = f"{self.BASE_URL}{path}?{urllib.parse.urlencode(safe_params)}"
        request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "sports-tv-digest/1.0"})
        last_error: Exception | None = None
        for attempt in range(1, self.attempts + 1):
            try:
                with self._opener(request, timeout=self.timeout) as response:
                    return json.loads(response.read())
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in {408, 425, 429, 500, 502, 503, 504}:
                    raise ProviderNetworkError(f"TV Media rejected the request with HTTP {exc.code}") from exc
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                last_error = exc
            if attempt < self.attempts:
                self._sleeper(2 ** (attempt - 1))
        raise ProviderNetworkError(
            f"TV Media request failed after {self.attempts} attempts: {type(last_error).__name__}"
        ) from last_error

    def lineups(self) -> tuple[Lineup, ...]:
        payload = self._get("/lineups", {"postalCode": self.postal_code, "detail": "brief"})
        if not isinstance(payload, list):
            raise ProviderSchemaError("TV Media lineups response must be an array")
        result: list[Lineup] = []
        for index, item in enumerate(payload):
            if not isinstance(item, dict) or "lineupID" not in item:
                raise ProviderSchemaError(f"Missing lineupID at $[{index}]")
            result.append(
                Lineup(
                    str(item["lineupID"]),
                    str(item.get("lineupName", "Unnamed lineup")),
                    str(item.get("lineupType", "")),
                    str(item.get("providerName", "")),
                )
            )
        return tuple(result)

    def selected_lineups(self) -> tuple[Lineup, ...]:
        available = self.lineups()
        configured = tuple(
            value.strip() for value in os.environ.get("TVMEDIA_LINEUP_IDS", "").split(",") if value.strip()
        )
        if configured:
            by_id = {lineup.lineup_id: lineup for lineup in available}
            missing = [lineup_id for lineup_id in configured if lineup_id not in by_id]
            if missing:
                raise ProviderSchemaError(
                    "Configured TVMEDIA_LINEUP_IDS not returned for HOME_ZIP: " + ", ".join(missing)
                )
            return tuple(by_id[lineup_id] for lineup_id in configured)
        selected = tuple(
            lineup
            for lineup in available
            if lineup.lineup_type == "OTA" or "youtube" in f"{lineup.name} {lineup.provider}".casefold()
        )
        if not selected:
            raise ProviderSchemaError(
                "No OTA or YouTube TV lineup was found. Run --list-lineups and set TVMEDIA_LINEUP_IDS."
            )
        return selected

    def listings(self, lineup_id: str, start: datetime, end: datetime) -> tuple[Listing, ...]:
        payload = self._get(
            f"/lineups/{urllib.parse.quote(lineup_id, safe='')}/listings",
            {
                "start": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M"),
                "end": end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M"),
                "timezone": "UTC",
                "sportEventsOnly": "true",
                "detail": "brief",
            },
        )
        if not isinstance(payload, list):
            raise ProviderSchemaError(f"TV Media listings response for {lineup_id} must be an array")
        result: list[Listing] = []
        for item in payload:
            if not isinstance(item, dict) or not isinstance(item.get("listDateTime"), str):
                continue
            try:
                listing_time = datetime.fromisoformat(item["listDateTime"].replace("Z", "+00:00"))
            except ValueError:
                continue
            if listing_time.tzinfo is None:
                listing_time = listing_time.replace(tzinfo=timezone.utc)
            result.append(
                Listing(
                    listing_time,
                    str(item.get("team1") or ""),
                    str(item.get("team2") or ""),
                    str(item.get("showName") or ""),
                    str(item.get("callsign") or ""),
                )
            )
        return tuple(result)

    def enrich(self, games: tuple[Game, ...], teams: tuple[TeamConfig, ...]) -> tuple[Game, ...]:
        if not games:
            return games
        team_by_id = {(team.league, team.provider_team_id): team for team in teams}
        start = min(game.start_time for game in games) - timedelta(hours=1)
        end = max(game.start_time for game in games) + timedelta(hours=5)
        windows: list[tuple[datetime, datetime]] = []
        window_start = start
        while window_start < end:
            window_end = min(window_start + timedelta(days=6, hours=23), end)
            windows.append((window_start, window_end))
            window_start = window_end
        listings = tuple(
            listing
            for lineup in self.selected_lineups()
            for window_start, window_end in windows
            for listing in self.listings(lineup.lineup_id, window_start, window_end)
        )
        enriched: list[Game] = []
        for game in games:
            team = team_by_id[(game.league, game.provider_team_id)]
            names = {
                team.name.casefold(),
                *(alias.casefold() for alias in team.aliases if len(alias.strip()) >= 4),
            }
            matched = any(
                abs((listing.start_time - game.start_time).total_seconds()) <= 3 * 3600
                and any(name in f"{listing.team1} {listing.team2} {listing.show_name}".casefold() for name in names)
                for listing in listings
            )
            enriched.append(replace(game, local_listing_confirmed=matched))
        return tuple(enriched)

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

from ..models import Game
from .base import ProviderNetworkError, ProviderSchemaError


class EspnProvider:
    BASE_URL = "https://site.api.espn.com/apis/site/v2/sports"

    def __init__(
        self,
        *,
        timeout: float = 20.0,
        attempts: int = 3,
        diagnostics_dir: str | Path = "diagnostics",
        opener: Callable[..., Any] = urllib.request.urlopen,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout = timeout
        self.attempts = attempts
        self.diagnostics_dir = Path(diagnostics_dir)
        self._opener = opener
        self._sleeper = sleeper

    def fetch_date(self, league: str, day: date) -> tuple[Game, ...]:
        encoded_league = "/".join(urllib.parse.quote(part, safe=".-") for part in league.split("/"))
        url = f"{self.BASE_URL}/{encoded_league}/scoreboard?dates={day:%Y%m%d}&limit=500"
        payload = self._request_json(url, league, day)
        try:
            return self.parse(payload, league, source_url=url)
        except ProviderSchemaError:
            self._write_diagnostic(league, day, json.dumps(payload, indent=2).encode("utf-8"))
            raise

    def _request_json(self, url: str, league: str, day: date) -> dict[str, Any]:
        request = urllib.request.Request(
            url,
            headers={"Accept": "application/json", "Accept-Encoding": "identity", "User-Agent": "sports-tv-digest/1.0"},
        )
        last_error: Exception | None = None
        for attempt in range(1, self.attempts + 1):
            try:
                with self._opener(request, timeout=self.timeout) as response:
                    data = response.read()
                payload = json.loads(data)
                if not isinstance(payload, dict):
                    self._write_diagnostic(league, day, data)
                    raise ProviderSchemaError("ESPN response root must be an object at path $")
                return payload
            except ProviderSchemaError:
                raise
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                self._write_diagnostic(league, day, data if "data" in locals() else b"")
                raise ProviderSchemaError(f"ESPN returned invalid JSON: {exc}") from exc
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in {408, 425, 429, 500, 502, 503, 504}:
                    raise ProviderNetworkError(f"ESPN request failed permanently with HTTP {exc.code}") from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
            if attempt < self.attempts:
                self._sleeper((2 ** (attempt - 1)) + random.uniform(0, 0.25))
        raise ProviderNetworkError(
            f"ESPN request failed after {self.attempts} attempts: {type(last_error).__name__}"
        ) from last_error

    @staticmethod
    def _required(obj: dict[str, Any], key: str, path: str, expected: type | tuple[type, ...]) -> Any:
        if key not in obj:
            raise ProviderSchemaError(f"Missing essential field at {path}.{key}")
        value = obj[key]
        if not isinstance(value, expected):
            expected_name = (
                " or ".join(item.__name__ for item in expected)
                if isinstance(expected, tuple)
                else expected.__name__
            )
            raise ProviderSchemaError(f"Expected {expected_name} at {path}.{key}, got {type(value).__name__}")
        return value

    @classmethod
    def parse(cls, payload: dict[str, Any], league: str, source_url: str) -> tuple[Game, ...]:
        events = cls._required(payload, "events", "$", list)
        games: list[Game] = []
        for event_index, event in enumerate(events):
            path = f"$.events[{event_index}]"
            if not isinstance(event, dict):
                raise ProviderSchemaError(f"Expected object at {path}")
            event_id = str(cls._required(event, "id", path, (str, int)))
            date_text = cls._required(event, "date", path, str)
            try:
                start = datetime.fromisoformat(date_text.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ProviderSchemaError(f"Invalid ISO date at {path}.date: {date_text}") from exc
            if start.tzinfo is None:
                raise ProviderSchemaError(f"Date lacks timezone at {path}.date")
            competitions = cls._required(event, "competitions", path, list)
            if not competitions or not isinstance(competitions[0], dict):
                raise ProviderSchemaError(f"Expected a competition object at {path}.competitions[0]")
            competition = competitions[0]
            cpath = f"{path}.competitions[0]"
            competitors = cls._required(competition, "competitors", cpath, list)
            parsed_teams: list[tuple[str, str, str]] = []
            for competitor_index, competitor in enumerate(competitors):
                tpath = f"{cpath}.competitors[{competitor_index}]"
                if not isinstance(competitor, dict):
                    raise ProviderSchemaError(f"Expected object at {tpath}")
                team_obj = cls._required(competitor, "team", tpath, dict)
                team_id = str(cls._required(team_obj, "id", f"{tpath}.team", (str, int)))
                display_name = team_obj.get("displayName") or team_obj.get("shortDisplayName")
                if not isinstance(display_name, str) or not display_name:
                    raise ProviderSchemaError(f"Missing essential team name at {tpath}.team.displayName")
                home_away = cls._required(competitor, "homeAway", tpath, str)
                if home_away not in {"home", "away"}:
                    raise ProviderSchemaError(f"Invalid homeAway at {tpath}.homeAway")
                parsed_teams.append((team_id, display_name, home_away))
            if len(parsed_teams) < 2:
                raise ProviderSchemaError(f"Expected at least two teams at {cpath}.competitors")

            broadcasts: list[str] = []
            raw_broadcasts = competition.get("broadcasts") or []
            if not isinstance(raw_broadcasts, list):
                raise ProviderSchemaError(f"Expected array at {cpath}.broadcasts")
            for broadcast in raw_broadcasts:
                if not isinstance(broadcast, dict):
                    continue
                names = broadcast.get("names") or []
                if isinstance(names, list):
                    broadcasts.extend(name.strip() for name in names if isinstance(name, str) and name.strip())
            broadcaster_tuple = tuple(dict.fromkeys(broadcasts))
            status = "Scheduled"
            status_obj = event.get("status")
            if isinstance(status_obj, dict):
                status_type = status_obj.get("type")
                if isinstance(status_type, dict):
                    status = status_type.get("description") or status_type.get("detail") or status
            event_url = source_url
            links = event.get("links") or []
            if isinstance(links, list):
                for link in links:
                    if isinstance(link, dict) and isinstance(link.get("href"), str):
                        event_url = link["href"]
                        break

            for team_id, team_name, home_away in parsed_teams:
                opponent = next(name for other_id, name, _ in parsed_teams if other_id != team_id)
                games.append(
                    Game(
                        team_name,
                        opponent,
                        start,
                        home_away,
                        str(status),
                        broadcaster_tuple,
                        event_url,
                        event_id,
                        team_id,
                        league,
                    )
                )
        return tuple(games)

    def _write_diagnostic(self, league: str, day: date, data: bytes) -> None:
        self.diagnostics_dir.mkdir(parents=True, exist_ok=True)
        safe_league = league.replace("/", "_")
        sample = data[:100_000].decode("utf-8", errors="replace")
        (self.diagnostics_dir / f"espn_{safe_league}_{day.isoformat()}.txt").write_text(
            sample, encoding="utf-8"
        )

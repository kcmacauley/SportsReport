from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class Availability(str, Enum):
    ANTENNA = "Antenna / local network"
    YOUTUBE_TV = "YouTube TV"
    STREAMING = "Streaming"
    REGIONAL = "Regional / additional package"
    UNAVAILABLE = "Not included with your services"
    TBD = "TV / streaming TBD"
    UNCLASSIFIED = "Unclassified"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Broadcast:
    name: str
    availability: Availability = Availability.UNCLASSIFIED

    @property
    def watchable(self) -> bool:
        return self.availability in {
            Availability.ANTENNA,
            Availability.YOUTUBE_TV,
            Availability.STREAMING,
        }


@dataclass(frozen=True, slots=True)
class Game:
    team: str
    opponent: str
    start_time: datetime
    home_away: str
    status: str
    broadcasters: tuple[str, ...]
    source_url: str
    provider_id: str
    provider_team_id: str
    league: str
    local_listing_confirmed: bool | None = None

    def __post_init__(self) -> None:
        if self.start_time.tzinfo is None:
            raise ValueError("Game.start_time must be timezone-aware")
        if self.home_away not in {"home", "away"}:
            raise ValueError("Game.home_away must be 'home' or 'away'")

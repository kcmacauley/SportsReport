from __future__ import annotations

import re

from .config import AppConfig
from .models import Availability, Broadcast


def _key(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def normalize_channel(name: str, config: AppConfig) -> str:
    cleaned = re.sub(r"\s+", " ", name).strip()
    return config.channel_aliases.get(_key(cleaned), cleaned)


def classify_channel(
    name: str,
    config: AppConfig,
    *,
    league: str | None = None,
    provider_team_id: str | None = None,
    local_listing_confirmed: bool | None = None,
) -> Broadcast:
    normalized = normalize_channel(name, config)
    key = _key(normalized)
    categories = config.channel_categories
    is_linear = any(key in categories[name] for name in ("antenna", "youtube_tv", "regional"))
    if key in config.unavailable_channels:
        availability = Availability.UNAVAILABLE
    elif local_listing_confirmed is False and is_linear:
        availability = Availability.UNAVAILABLE
    elif (
        league in config.local_channel_team_ids
        and key in config.local_channel_team_ids[league]
        and provider_team_id not in config.local_channel_team_ids[league][key]
    ):
        availability = Availability.UNAVAILABLE
    elif key in categories["antenna"]:
        availability = Availability.ANTENNA
    elif key in categories["youtube_tv"]:
        availability = Availability.YOUTUBE_TV
    elif key in categories["streaming"]:
        availability = Availability.STREAMING
    elif key in categories["regional"]:
        availability = Availability.REGIONAL
    else:
        availability = Availability.UNCLASSIFIED
    return Broadcast(normalized, availability)


def classify_broadcasts(
    names: tuple[str, ...],
    config: AppConfig,
    *,
    league: str | None = None,
    provider_team_id: str | None = None,
    local_listing_confirmed: bool | None = None,
) -> tuple[Broadcast, ...]:
    if not names:
        return (Broadcast("TBD", Availability.TBD),)
    unique: dict[str, Broadcast] = {}
    for name in names:
        broadcast = classify_channel(
            name,
            config,
            league=league,
            provider_team_id=provider_team_id,
            local_listing_confirmed=local_listing_confirmed,
        )
        # Unknown provider values are intentionally hidden from the digest. They
        # remain harmless when ESPN adds a new broadcaster or alternate feed.
        if broadcast.availability == Availability.UNCLASSIFIED:
            continue
        unique.setdefault(_key(broadcast.name), broadcast)
    return tuple(unique.values()) or (Broadcast("TBD", Availability.TBD),)

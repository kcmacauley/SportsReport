from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

from .config import AppConfig, TeamConfig
from .models import Game
from .providers.base import ProviderError
from .providers.espn import EspnProvider


def fetch_games(
    config: AppConfig,
    start: date,
    *,
    provider: EspnProvider | None = None,
    max_workers: int = 6,
) -> tuple[Game, ...]:
    provider = provider or EspnProvider(diagnostics_dir=Path("diagnostics"))
    teams_by_league: dict[str, dict[str, TeamConfig]] = {}
    for team in config.enabled_teams:
        teams_by_league.setdefault(team.league, {})[team.provider_team_id] = team
    requests = [
        (league, start + timedelta(days=offset))
        for league in teams_by_league
        for offset in range(config.look_ahead_days)
    ]
    fetched: list[Game] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=min(max_workers, max(1, len(requests)))) as pool:
        futures = {pool.submit(provider.fetch_date, league, day): (league, day) for league, day in requests}
        for future in as_completed(futures):
            league, day = futures[future]
            try:
                fetched.extend(future.result())
            except ProviderError as exc:
                errors.append(f"{league} on {day}: {exc}")
            except Exception as exc:  # Ensure one failed feed cannot yield a partial email.
                errors.append(f"{league} on {day}: unexpected {type(exc).__name__}: {exc}")
    if errors:
        raise ProviderError("One or more schedule feeds failed:\n- " + "\n- ".join(sorted(errors)))

    selected: dict[tuple[str, str], Game] = {}
    for game in fetched:
        configured = teams_by_league.get(game.league, {}).get(game.provider_team_id)
        if configured is None:
            continue
        normalized = Game(
            configured.name,
            game.opponent,
            game.start_time,
            game.home_away,
            game.status,
            game.broadcasters,
            game.source_url,
            game.provider_id,
            game.provider_team_id,
            game.league,
            game.local_listing_confirmed,
        )
        selected[(configured.name, game.provider_id)] = normalized
    return tuple(sorted(selected.values(), key=lambda item: (item.start_time, item.team)))

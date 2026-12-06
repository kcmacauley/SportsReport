from __future__ import annotations

from datetime import date
from typing import Protocol

from ..models import Game


class ProviderError(RuntimeError):
    """Base error for provider failures."""


class ProviderNetworkError(ProviderError):
    """A remote request failed after retries."""


class ProviderSchemaError(ProviderError):
    """The provider returned incompatible data."""


class ScheduleProvider(Protocol):
    def fetch_date(self, league: str, day: date) -> tuple[Game, ...]: ...

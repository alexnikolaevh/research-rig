from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

INTERVALS = ("1d", "30m", "5m", "1m")


@dataclass
class Bar:
    symbol: str
    interval: str
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int
    source: str


@dataclass
class Quote:
    symbol: str
    ts: datetime
    bid: float | None
    ask: float | None
    last: float | None
    volume: int | None
    source: str
    raw: dict = field(default_factory=dict)


class MarketDataProvider(Protocol):
    name: str

    async def price_history(self, symbol: str, interval: str, start: datetime, end: datetime) -> list[Bar]: ...

    async def quotes(self, symbols: list[str]) -> list[Quote]: ...

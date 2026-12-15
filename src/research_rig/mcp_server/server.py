"""MCP data server — the only component that touches Postgres or the market-data provider.

Read-through cache: history requests are served from Postgres when it covers the range,
otherwise fetched from the provider (Schwab or mock), stored, then served.

Runs over stdio (spawned by the web app), or standalone for any MCP client:
    uv run python -m research_rig.mcp_server.server
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from mcp.server.fastmcp import FastMCP

from research_rig import db
from research_rig.providers import get_provider
from research_rig.providers.base import INTERVALS

mcp = FastMCP("research-rig-data")
_provider = None


def provider():
    global _provider
    if _provider is None:
        _provider = get_provider()
    return _provider


def _parse(value: str | None, default: datetime, end_of_day: bool = False) -> datetime:
    if not value:
        return default
    dt = datetime.fromisoformat(value)
    if end_of_day and len(value) == 10:  # bare 'YYYY-MM-DD' end date: include that whole day
        dt += timedelta(days=1, microseconds=-1)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(row: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in row.items()}


@mcp.tool()
async def get_price_history(
    symbol: str,
    interval: str = "1d",
    start: str | None = None,
    end: str | None = None,
    refresh: bool = False,
) -> dict:
    """OHLCV bars for one symbol.

    interval: one of '1d', '30m', '5m', '1m'. start/end: ISO dates (default: last 365 days).
    refresh: force a re-fetch from the provider instead of using the Postgres cache.
    """
    if interval not in INTERVALS:
        raise ValueError(f"interval must be one of {INTERVALS}")
    symbol = symbol.upper()
    end_dt = min(_parse(end, datetime.now(timezone.utc), end_of_day=True), datetime.now(timezone.utc))
    start_dt = _parse(start, end_dt - timedelta(days=365))

    slack = timedelta(days=5 if interval == "1d" else 3)  # weekends / holidays
    src = provider().name
    now = datetime.now(timezone.utc)
    cov = await db.coverage(symbol, interval, src)
    fetched = 0
    if refresh or not cov or cov["first"] > start_dt + slack:
        # Nothing usable cached: fetch the whole range.
        fetched = await db.upsert_bars(await provider().price_history(symbol, interval, start_dt, end_dt))
    elif cov["last"] < end_dt - slack or end_dt > now - timedelta(days=3):
        # Cached history is fine, but the tail may be stale (e.g. a range ending today):
        # fetch only from the last stored bar onward.
        tail_start = max(start_dt, cov["last"] - timedelta(days=1))
        fetched = await db.upsert_bars(await provider().price_history(symbol, interval, tail_start, end_dt))

    rows = await db.get_bars(symbol, interval, start_dt, end_dt, src)
    return {
        "symbol": symbol,
        "interval": interval,
        "from_cache": not fetched,
        "sources": sorted({r["source"] for r in rows}),
        "count": len(rows),
        "bars": [_iso(r) for r in rows],
    }


@mcp.tool()
async def get_quotes(symbols: list[str]) -> dict:
    """Current quotes (bid/ask/last/volume) for one or more symbols. Each call is logged to Postgres."""
    quotes = await provider().quotes([s.upper() for s in symbols])
    await db.insert_quotes(quotes)
    return {
        "quotes": [
            {"symbol": q.symbol, "ts": q.ts.isoformat(), "bid": q.bid, "ask": q.ask,
             "last": q.last, "volume": q.volume, "source": q.source}
            for q in quotes
        ]
    }


@mcp.tool()
async def list_cached_data() -> dict:
    """Which symbols/intervals are already stored in Postgres, with date ranges and bar counts."""
    return {"series": [_iso(r) for r in await db.list_symbols()]}


if __name__ == "__main__":
    mcp.run()  # stdio transport

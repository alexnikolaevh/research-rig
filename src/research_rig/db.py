"""Postgres access. Only the MCP data server imports this module."""

from __future__ import annotations

import json
from datetime import datetime

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from research_rig.config import get_settings
from research_rig.providers.base import Bar, Quote

_pool: AsyncConnectionPool | None = None


async def pool() -> AsyncConnectionPool:
    """Open the pool lazily so the server can start even if the DB is down."""
    global _pool
    if _pool is None:
        p = AsyncConnectionPool(
            get_settings().database_url, min_size=1, max_size=5, open=False,
            kwargs={"row_factory": dict_row},
        )
        try:
            await p.open(wait=True, timeout=10)
        except Exception as e:
            await p.close()
            raise RuntimeError("Postgres is not reachable. Start it with: docker compose up -d") from e
        _pool = p
    return _pool


async def upsert_bars(bars: list[Bar]) -> int:
    if not bars:
        return 0
    p = await pool()
    async with p.connection() as conn, conn.cursor() as cur:
        await cur.executemany(
            """
            INSERT INTO price_bars (symbol, interval, ts, open, high, low, close, volume, source)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (symbol, interval, ts) DO UPDATE SET
              open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
              close = EXCLUDED.close, volume = EXCLUDED.volume,
              source = EXCLUDED.source, fetched_at = now()
            """,
            [(b.symbol, b.interval, b.ts, b.open, b.high, b.low, b.close, b.volume, b.source) for b in bars],
        )
    return len(bars)


async def get_bars(symbol: str, interval: str, start: datetime, end: datetime, source: str) -> list[dict]:
    """Only rows from `source`, so cached mock data is never served as live data (and vice versa)."""
    p = await pool()
    async with p.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            """
            SELECT ts, open, high, low, close, volume, source FROM price_bars
            WHERE symbol = %s AND interval = %s AND source = %s AND ts BETWEEN %s AND %s
            ORDER BY ts
            """,
            (symbol, interval, source, start, end),
        )
        return await cur.fetchall()


async def coverage(symbol: str, interval: str, source: str) -> dict | None:
    p = await pool()
    async with p.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT min(ts) AS first, max(ts) AS last, count(*) AS n FROM price_bars "
            "WHERE symbol = %s AND interval = %s AND source = %s",
            (symbol, interval, source),
        )
        row = await cur.fetchone()
        return row if row and row["n"] else None


async def list_symbols() -> list[dict]:
    p = await pool()
    async with p.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            """
            SELECT symbol, interval, min(ts) AS first, max(ts) AS last, count(*) AS bars,
                   string_agg(DISTINCT source, ',') AS sources
            FROM price_bars GROUP BY symbol, interval ORDER BY symbol, interval
            """
        )
        return await cur.fetchall()


async def insert_quotes(quotes: list[Quote]) -> None:
    if not quotes:
        return
    p = await pool()
    async with p.connection() as conn, conn.cursor() as cur:
        await cur.executemany(
            "INSERT INTO quotes (symbol, ts, bid, ask, last, volume, source, raw) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            [(q.symbol, q.ts, q.bid, q.ask, q.last, q.volume, q.source, json.dumps(q.raw)) for q in quotes],
        )

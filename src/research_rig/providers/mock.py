"""Synthetic market data (geometric Brownian motion) so the app runs before Schwab keys arrive.

Deterministic per symbol, so repeated runs give the same history. Every row is tagged
source='mock' and the agent is told to say so.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from research_rig.providers.base import Bar, Quote

_FREQ = {"1d": "B", "30m": "30min", "5m": "5min", "1m": "1min"}
_BARS_PER_YEAR = {"1d": 252, "30m": 252 * 13, "5m": 252 * 78, "1m": 252 * 390}


def _seed(symbol: str) -> int:
    return int(hashlib.sha256(symbol.encode()).hexdigest()[:8], 16)


class MockProvider:
    name = "mock"

    async def price_history(self, symbol: str, interval: str, start: datetime, end: datetime) -> list[Bar]:
        idx = pd.date_range(start, end, freq=_FREQ[interval], tz="UTC")
        if interval != "1d":  # keep regular US session hours only (14:30–21:00 UTC)
            idx = idx[(idx.dayofweek < 5) & (idx.time >= pd.Timestamp("14:30").time())
                      & (idx.time < pd.Timestamp("21:00").time())]
        if len(idx) == 0:
            return []

        # Generate from a fixed epoch so overlapping requests give identical prices.
        rng = np.random.default_rng(_seed(symbol + interval))
        epoch = pd.Timestamp("2000-01-03", tz="UTC")
        # (Daily bars are fully deterministic; intraday mock bars are only deterministic per request.)
        n_before = max(len(pd.date_range(epoch, idx[0], freq="B")) - 1, 0) if interval == "1d" else 0
        mu, sigma = 0.07 + (_seed(symbol) % 10) / 100, 0.15 + (_seed(symbol) % 25) / 100
        dt = 1 / _BARS_PER_YEAR[interval]
        shocks = rng.standard_normal(n_before + len(idx))
        log_ret = (mu - sigma**2 / 2) * dt + sigma * np.sqrt(dt) * shocks
        close = (50 + _seed(symbol) % 400) * np.exp(np.cumsum(log_ret)[n_before:])
        open_ = np.concatenate([[close[0]], close[:-1]])
        spread = np.abs(rng.standard_normal(len(idx))) * sigma * np.sqrt(dt) * close
        vol = rng.integers(1_000_000, 20_000_000, len(idx))

        return [
            Bar(symbol, interval, ts.to_pydatetime(), float(o), float(max(o, c) + s), float(min(o, c) - s),
                float(c), int(v), self.name)
            for ts, o, c, s, v in zip(idx, open_, close, spread, vol)
        ]

    async def quotes(self, symbols: list[str]) -> list[Quote]:
        now = datetime.now(timezone.utc)
        out = []
        for sym in symbols:
            bars = await self.price_history(sym, "1d", now - timedelta(days=10), now)
            last = bars[-1].close * (1 + np.random.default_rng().normal(0, 0.002))
            out.append(Quote(sym, now, round(last - 0.01, 2), round(last + 0.01, 2), round(last, 2),
                             bars[-1].volume, self.name))
        return out

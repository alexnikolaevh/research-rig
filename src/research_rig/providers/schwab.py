"""Schwab Trader API via schwab-py (https://schwab-py.readthedocs.io).

Needs a token file created once, interactively, by `uv run python scripts/schwab_auth.py`.
Schwab refresh tokens expire after 7 days — re-run that script weekly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from research_rig.config import get_settings
from research_rig.providers.base import Bar, Quote


class SchwabProvider:
    name = "schwab"

    def __init__(self) -> None:
        from schwab import auth

        s = get_settings()
        if not Path(s.schwab_token_path).exists():
            raise RuntimeError(
                f"No Schwab token at {s.schwab_token_path}. Run: uv run python scripts/schwab_auth.py"
            )
        self._client = auth.client_from_token_file(
            s.schwab_token_path, s.schwab_app_key, s.schwab_app_secret, asyncio=True
        )

    async def price_history(self, symbol: str, interval: str, start: datetime, end: datetime) -> list[Bar]:
        c = self._client
        fetch = {
            "1d": c.get_price_history_every_day,
            "30m": c.get_price_history_every_thirty_minutes,
            "5m": c.get_price_history_every_five_minutes,
            "1m": c.get_price_history_every_minute,
        }[interval]
        resp = await fetch(symbol, start_datetime=start, end_datetime=end)
        resp.raise_for_status()
        return [
            Bar(symbol, interval, self._ts(k["datetime"], interval),
                k["open"], k["high"], k["low"], k["close"], int(k.get("volume", 0)), self.name)
            for k in resp.json().get("candles", [])
        ]

    @staticmethod
    def _ts(ms: int, interval: str) -> datetime:
        """Daily candles arrive stamped around US midnight (05:00 or 06:00 UTC — the current
        day's is sometimes an hour off). The UTC date is the trading date in both cases, so
        store them as that date at 00:00 UTC: one key per day."""
        dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
        if interval != "1d":
            return dt
        return datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc)

    async def quotes(self, symbols: list[str]) -> list[Quote]:
        resp = await self._client.get_quotes(symbols)
        resp.raise_for_status()
        out = []
        for sym, payload in resp.json().items():
            q = payload.get("quote", {})
            ts_ms = q.get("quoteTime") or q.get("tradeTime")
            ts = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc) if ts_ms else datetime.now(timezone.utc)
            out.append(Quote(sym, ts, q.get("bidPrice"), q.get("askPrice"), q.get("lastPrice"),
                             q.get("totalVolume"), self.name, payload))
        return out

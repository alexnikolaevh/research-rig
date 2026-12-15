"""The quant research analyst: a LangChain agent whose only data access is the MCP server.

The LLM sees two kinds of tools:
  * MCP tools for small lookups (quotes, what's cached)
  * local analysis tools that pull full price history from MCP, compute stats in pandas/scipy,
    and return compact summaries — so raw bar data never floods the model's context.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import AsyncExitStack
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from langchain.agents import create_agent
from langchain_anthropic import ChatAnthropic
from langchain_core.tools import tool
from langchain_mcp_adapters.tools import load_mcp_tools
from langgraph.checkpoint.memory import InMemorySaver
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from research_rig.agent import stats
from research_rig.config import get_settings

SYSTEM_PROMPT = """You are a quantitative research analyst. You answer questions about markets
with statistics computed from real data, never from memory.

How you work:
- Each user message starts with the current date/time. Use it to resolve relative ranges
  ("last 2 years", "YTD") into explicit ISO dates, and to judge whether quotes are fresh.
- Always pull data through your tools. If a number isn't in a tool result, don't state it.
- Prefer the analysis tools (performance, distribution_tests, correlation, regression,
  rolling_volatility) over raw data. Use get_quotes for live prices.
- State the sample: symbols, interval, date range, number of observations.
- Interpret results briefly (what the number means, and its caveats: sample size,
  non-normality, regime changes, survivorship). Statistics describe the past; never give
  personalized investment advice or recommendations to buy or sell.
- If any tool result shows source "mock", say clearly at the top of your answer that the
  data is SYNTHETIC test data, not real market data.
- Keep answers tight: a short summary, then a compact table of the key numbers.
"""

PROJECT_ROOT = Path(__file__).resolve().parents[3]

# MCP tools the LLM may call directly. get_price_history is used internally by analysis tools.
LLM_VISIBLE_MCP_TOOLS = {"get_quotes", "list_cached_data"}


class Analyst:
    def __init__(self) -> None:
        self._stack = AsyncExitStack()
        self.session: ClientSession | None = None
        self.agent = None

    async def start(self) -> None:
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "research_rig.mcp_server.server"],
            env=dict(os.environ), cwd=str(PROJECT_ROOT),  # so the server sees .env
        )
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()

        mcp_tools = [t for t in await load_mcp_tools(self.session) if t.name in LLM_VISIBLE_MCP_TOOLS]
        s = get_settings()
        model = ChatAnthropic(model=s.llm_model, max_tokens=16000, api_key=s.anthropic_api_key or None)
        self.agent = create_agent(
            model,
            tools=mcp_tools + self._analysis_tools(),
            system_prompt=SYSTEM_PROMPT,
            checkpointer=InMemorySaver(),  # per-thread chat memory (lost on restart)
        )

    async def stop(self) -> None:
        await self._stack.aclose()

    async def ask(self, message: str, thread_id: str) -> dict:
        # The model has no clock: stamp each question with the current US market time, so
        # "last 2 years" resolves correctly and today's quotes aren't mistaken for stale data.
        now = datetime.now(ZoneInfo("America/New_York"))
        stamped = f"[Current date/time: {now:%Y-%m-%d %H:%M} ET, {now:%A}]\n\n{message}"
        result = await self.agent.ainvoke(
            {"messages": [{"role": "user", "content": stamped}]},
            config={"configurable": {"thread_id": thread_id}},
        )
        msgs = result["messages"]
        # Tool calls made during this turn (after the last human message).
        last_human = max(i for i, m in enumerate(msgs) if m.type == "human")
        tool_calls = [
            {"name": tc["name"], "args": tc["args"]}
            for m in msgs[last_human:] if m.type == "ai" for tc in (m.tool_calls or [])
        ]
        return {"reply": msgs[-1].text, "tool_calls": tool_calls}

    # ---- data access through MCP -------------------------------------------------------

    async def _call(self, name: str, args: dict) -> dict:
        res = await self.session.call_tool(name, args)
        if res.isError:
            raise RuntimeError(" ".join(getattr(c, "text", "") for c in res.content))
        if res.structuredContent:
            data = res.structuredContent
            return data.get("result", data) if set(data) == {"result"} else data
        return json.loads(res.content[0].text)

    async def _closes(self, symbol: str, interval: str, start: str | None, end: str | None) -> tuple[pd.Series, list[str]]:
        data = await self._call("get_price_history",
                                {"symbol": symbol, "interval": interval, "start": start, "end": end})
        if not data["bars"]:
            raise ValueError(f"No data for {symbol} {interval} {start}..{end}")
        df = pd.DataFrame(data["bars"])
        s = pd.Series(df["close"].values, index=pd.to_datetime(df["ts"]), name=data["symbol"])
        return s, data["sources"]

    def _analysis_tools(self):
        a = self

        @tool
        async def performance(symbol: str, start: str | None = None, end: str | None = None,
                              interval: str = "1d", risk_free_rate: float = 0.0) -> dict:
            """Return/risk profile: total & annualized return, volatility, Sharpe, Sortino, max drawdown,
            skew, kurtosis. Dates are ISO (YYYY-MM-DD); default last 365 days. interval: 1d|30m|5m|1m."""
            close, src = await a._closes(symbol, interval, start, end)
            return {"symbol": close.name, "interval": interval, "sources": src,
                    **stats.performance(close, interval, risk_free_rate)}

        @tool
        async def distribution_tests(symbol: str, start: str | None = None, end: str | None = None,
                                     interval: str = "1d") -> dict:
            """Jarque-Bera normality, ADF stationarity (prices & returns), lag-1 autocorrelation,
            95% historical VaR and CVaR of log returns."""
            close, src = await a._closes(symbol, interval, start, end)
            return {"symbol": close.name, "sources": src, **stats.distribution_tests(close)}

        @tool
        async def correlation(symbols: list[str], start: str | None = None, end: str | None = None,
                              interval: str = "1d") -> dict:
            """Pairwise correlation matrix of log returns for 2+ symbols over a common date range."""
            series, src = [], set()
            for s in symbols:
                c, sr = await a._closes(s, interval, start, end)
                series.append(c)
                src.update(sr)
            return {"sources": sorted(src), **stats.correlation(pd.concat(series, axis=1, join="inner"))}

        @tool
        async def regression(symbol: str, benchmark: str = "SPY", start: str | None = None,
                             end: str | None = None, interval: str = "1d") -> dict:
            """OLS of symbol returns on benchmark returns: beta, alpha (annualized), R², p-value."""
            y, s1 = await a._closes(symbol, interval, start, end)
            x, s2 = await a._closes(benchmark, interval, start, end)
            return {"symbol": y.name, "benchmark": x.name, "sources": sorted(set(s1 + s2)),
                    **stats.regression(y, x, interval)}

        @tool
        async def rolling_volatility(symbol: str, window: int = 21, start: str | None = None,
                                     end: str | None = None, interval: str = "1d") -> dict:
            """Annualized rolling volatility: current value, mean, range, and the current value's percentile."""
            close, src = await a._closes(symbol, interval, start, end)
            return {"symbol": close.name, "sources": src, **stats.rolling_volatility(close, window, interval)}

        @tool
        async def recent_bars(symbol: str, n: int = 10, interval: str = "1d") -> dict:
            """The last n OHLCV bars for a symbol (raw data, kept short on purpose)."""
            data = await a._call("get_price_history", {"symbol": symbol, "interval": interval})
            return {"symbol": data["symbol"], "sources": data["sources"], "bars": data["bars"][-min(n, 50):]}

        return [performance, distribution_tests, correlation, regression, rolling_volatility, recent_bars]

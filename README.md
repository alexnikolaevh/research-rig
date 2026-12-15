# Research Rig

A local quant-research web app: one **LangChain analyst agent** (Claude) that answers statistical
questions about historical and live market data, backed by one **MCP data server** that owns
Postgres and the Schwab API.

```
Browser ──► FastAPI (uvicorn) ──► Analyst agent (LangChain + Claude)
                                     │  MCP over stdio
                                     ▼
                             MCP data server ──► Postgres (cache: bars, quotes)
                                             └─► Schwab API  (or mock provider)
```

- **MCP server** (`src/research_rig/mcp_server/server.py`): tools `get_price_history`, `get_quotes`,
  `list_cached_data`. History is read-through cached in Postgres. Works with any MCP client too.
- **Agent** (`src/research_rig/agent/`): analysis tools (`performance`, `distribution_tests`,
  `correlation`, `regression`, `rolling_volatility`, `recent_bars`) pull data via MCP and compute in
  pandas/scipy/statsmodels, so raw bars never flood the model's context.
- **Web** (`src/research_rig/web/`): chat UI at `/`, API at `/api/chat`.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
cp .env.example .env          # add ANTHROPIC_API_KEY
docker compose up -d          # Postgres 17 on localhost:5432
uv sync
uv run uvicorn research_rig.web.app:app --reload
```

Open http://127.0.0.1:8000. With `DATA_PROVIDER=mock` all data is **synthetic** (the agent says so).

## Switching to Schwab

1. Register an app at https://developer.schwab.com (Market Data product), callback `https://127.0.0.1:8182`.
2. Put `SCHWAB_APP_KEY` / `SCHWAB_APP_SECRET` in `.env`, set `DATA_PROVIDER=schwab`.
3. `uv run python scripts/schwab_auth.py` — browser login, writes `.secrets/schwab_token.json`.
4. Re-run step 3 every 7 days (Schwab refresh tokens expire).

## Tests

```bash
uv run pytest
```

## Publishing

Secrets live only in `.env` and `.secrets/`, both gitignored. To publish:
`gh repo create research-rig --private --source . --push`.

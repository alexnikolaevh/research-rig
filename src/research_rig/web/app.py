"""FastAPI app, served by uvicorn:

    uv run uvicorn research_rig.web.app:app --reload
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from research_rig.agent.analyst import Analyst
from research_rig.config import get_settings

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.analyst = Analyst()
    await app.state.analyst.start()  # spawns the MCP data server as a subprocess
    yield
    await app.state.analyst.stop()


app = FastAPI(title="Research Rig", lifespan=lifespan)


class ChatIn(BaseModel):
    message: str
    thread_id: str | None = None


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
async def health():
    s = get_settings()
    return {"ok": True, "model": s.llm_model, "data_provider": s.data_provider}


@app.post("/api/chat")
async def chat(body: ChatIn):
    thread_id = body.thread_id or uuid.uuid4().hex
    try:
        out = await app.state.analyst.ask(body.message, thread_id)
    except Exception as e:  # surface errors in the UI instead of a bare 500
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}") from e
    return {"thread_id": thread_id, **out}

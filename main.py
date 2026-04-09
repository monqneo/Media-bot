"""FastAPI dashboard + swarm launcher.

Routes
──────
GET  /                  Landing page
GET  /dashboard         Main dashboard (subscription + stats)
GET  /logs              Live agent-conversation logs
GET  /agents            Agent management + preset activation
GET  /setup             Setup instructions

GET  /api/logs          JSON — last 50 messages
GET  /api/status        JSON — agent/subscription stats
GET  /api/presets       JSON — all presets
POST /api/activate      JSON — trigger a swarm task
GET  /stream/logs       SSE — real-time log stream
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from loguru import logger
from pydantic import BaseModel

# ── Project imports ───────────────────────────────────────────────────────────
from core import supabase_client as db
from core.config import get_settings

# Import bot runners (each starts its own asyncio loop via start_polling)
from bots.orchestrator import run as run_orchestrator
from bots.research_agent import run as run_research
from bots.content_agent import run as run_content
from bots.executor_agent import run as run_executor
from bots.analyst_agent import run as run_analyst

_settings = get_settings()

# ── Logging setup ─────────────────────────────────────────────────────────────
logger.remove()
logger.add(sys.stderr, level=_settings.log_level, colorize=True,
           format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | {message}")

# In-memory log queue for SSE broadcast
_log_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=500)


class _SSELogSink:
    """loguru sink that also pushes to the SSE queue."""
    def write(self, message: str) -> None:
        try:
            _log_queue.put_nowait(message.strip())
        except asyncio.QueueFull:
            pass


logger.add(_SSELogSink(), level="INFO",
           format="{time:HH:mm:ss} | {level:<8} | {message}")


# ── App lifespan ──────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Seed DB presets
    await db.init_db()

    # Launch all 5 bots as background tasks
    tasks = [
        asyncio.create_task(run_orchestrator(), name="orchestrator"),
        asyncio.create_task(run_research(),     name="research"),
        asyncio.create_task(run_content(),      name="content"),
        asyncio.create_task(run_executor(),     name="executor"),
        asyncio.create_task(run_analyst(),      name="analyst"),
    ]
    logger.success("All 5 bots started.")
    yield

    # Graceful shutdown
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    logger.info("All bots stopped.")


# ── FastAPI app ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="Telegram Agent Swarm Pro",
    version="2.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


# ── Pages ─────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def page_landing(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/dashboard", response_class=HTMLResponse)
async def page_dashboard(request: Request) -> HTMLResponse:
    users = await db.all_users()
    pro_count = sum(1 for u in users if u.get("subscription_status") == "pro")
    logs = await db.recent_logs(limit=10)
    presets = await db.get_presets()
    hidden = await db.get_hidden_group()
    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "total_users": len(users),
        "pro_users": pro_count,
        "recent_logs": logs,
        "presets": presets,
        "hidden_group": hidden,
        "settings": _settings,
    })


@app.get("/logs", response_class=HTMLResponse)
async def page_logs(request: Request) -> HTMLResponse:
    logs = await db.recent_logs(limit=100)
    return templates.TemplateResponse("logs.html", {
        "request": request,
        "logs": logs,
    })


@app.get("/agents", response_class=HTMLResponse)
async def page_agents(request: Request) -> HTMLResponse:
    presets = await db.get_presets()
    return templates.TemplateResponse("agents.html", {
        "request": request,
        "presets": presets,
        "settings": _settings,
    })


@app.get("/setup", response_class=HTMLResponse)
async def page_setup(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("setup.html", {"request": request, "settings": _settings})


# ── JSON API ──────────────────────────────────────────────────────────────────

@app.get("/api/logs")
async def api_logs(limit: int = 50) -> list[dict]:
    return await db.recent_logs(limit=min(limit, 200))


@app.get("/api/status")
async def api_status() -> dict:
    users = await db.all_users()
    pro_count = sum(1 for u in users if u.get("subscription_status") == "pro")
    hidden = await db.get_hidden_group()
    return {
        "total_users": len(users),
        "pro_users": pro_count,
        "hidden_group_configured": hidden is not None,
        "agents": [
            {"label": _settings.orchestrator.label, "username": _settings.orchestrator.username},
            {"label": _settings.research.label,     "username": _settings.research.username},
            {"label": _settings.content.label,      "username": _settings.content.username},
            {"label": _settings.executor.label,     "username": _settings.executor.username},
            {"label": _settings.analyst.label,      "username": _settings.analyst.username},
        ],
    }


@app.get("/api/presets")
async def api_presets() -> list[dict]:
    return await db.get_presets()


class ActivatePayload(BaseModel):
    preset_name: str
    topic: str
    telegram_id: int | None = None


@app.post("/api/activate")
async def api_activate(payload: ActivatePayload) -> dict:
    """Trigger a swarm run from the dashboard."""
    from bots.orchestrator import bot as orchestrator_bot
    from core import bot_to_bot as b2b

    preset = await db.get_preset(payload.preset_name)
    if not preset:
        raise HTTPException(status_code=404, detail="Preset not found")

    hidden = await db.get_hidden_group()
    if not hidden and not _settings.hidden_group_id:
        raise HTTPException(status_code=400, detail="Hidden group not configured")

    hidden_group_id = _settings.hidden_group_id or hidden["chat_id"]
    pipeline = b2b.get_pipeline(_settings)
    first_agent = pipeline[0] if pipeline else None
    if not first_agent:
        raise HTTPException(status_code=500, detail="No agents configured")

    task_text = preset["prompt_template"].replace("{topic}", payload.topic)
    task_id = await b2b.dispatch_task(
        orchestrator_bot,
        hidden_group_id,
        task_text,
        first_agent_username=first_agent,
        orchestrator_username=_settings.orchestrator.username,
    )
    return {"task_id": task_id, "preset": payload.preset_name, "status": "dispatched"}


# ── SSE — live log stream ─────────────────────────────────────────────────────

@app.get("/stream/logs")
async def stream_logs(request: Request) -> StreamingResponse:
    async def event_generator() -> AsyncGenerator[str, None]:
        yield "data: connected\n\n"
        while True:
            if await request.is_disconnected():
                break
            try:
                line = await asyncio.wait_for(_log_queue.get(), timeout=20.0)
                payload = json.dumps({"message": line})
                yield f"data: {payload}\n\n"
            except asyncio.TimeoutError:
                # Send a keep-alive comment
                yield ": keep-alive\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Entrypoint ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=_settings.dashboard_host,
        port=_settings.dashboard_port,
        reload=False,
        log_level=_settings.log_level.lower(),
    )

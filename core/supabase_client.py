"""Supabase client + typed helpers for all DB operations."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone, timedelta
from typing import Any

from loguru import logger
from supabase import create_client, Client

from core.config import get_settings

_settings = get_settings()

# Supabase is a sync client; we run it in a thread-pool executor so we don't
# block the asyncio event loop.
_client: Client = create_client(_settings.supabase_url, _settings.supabase_key)


def _run_sync(fn, *args, **kwargs):
    """Execute a synchronous Supabase call inside the running event loop."""
    loop = asyncio.get_event_loop()
    return loop.run_in_executor(None, lambda: fn(*args, **kwargs))


# ──────────────────────────────────────────────────────────────────────────────
# Schema initialisation (idempotent — run once on startup)
# ──────────────────────────────────────────────────────────────────────────────

INIT_SQL = """
-- users
create table if not exists users (
    id                   bigserial primary key,
    telegram_id          bigint unique not null,
    username             text,
    first_name           text,
    subscription_status  text not null default 'free',
    subscription_expires timestamptz,
    created_at           timestamptz not null default now()
);

-- agent conversations (bot-to-bot log)
create table if not exists agent_conversations (
    id           bigserial primary key,
    message_id   bigint,
    from_bot     text not null,
    to_bot       text,
    message_text text not null,
    chat_id      bigint,
    task_id      text,
    created_at   timestamptz not null default now()
);

-- swarm presets
create table if not exists swarm_presets (
    id               bigserial primary key,
    name             text unique not null,
    description      text,
    agents           text[],
    prompt_template  text,
    created_at       timestamptz not null default now()
);

-- hidden group registry
create table if not exists hidden_group (
    id          bigserial primary key,
    chat_id     bigint not null,
    chat_title  text,
    created_at  timestamptz not null default now()
);
"""

DEFAULT_PRESETS: list[dict[str, Any]] = [
    {
        "name": "Marketing Swarm",
        "description": "End-to-end campaign planner: research trends → create content → schedule → analyse ROI.",
        "agents": ["research", "content", "executor", "analyst"],
        "prompt_template": (
            "Run a full marketing campaign for: {topic}. "
            "Research the market, create compelling content, schedule posts, then analyse expected ROI."
        ),
    },
    {
        "name": "Customer Support Swarm",
        "description": "Auto-triage, research, draft response, escalate, track resolution.",
        "agents": ["research", "content", "executor", "analyst"],
        "prompt_template": (
            "Handle the following customer issue: {topic}. "
            "Research the problem, draft a helpful response, execute the resolution, and log the outcome."
        ),
    },
    {
        "name": "Sales Swarm",
        "description": "Lead research → personalised pitch → follow-up sequences → performance report.",
        "agents": ["research", "content", "executor", "analyst"],
        "prompt_template": (
            "Build a full sales pipeline for: {topic}. "
            "Research the prospect, craft personalised messages, execute outreach, and report conversion metrics."
        ),
    },
    {
        "name": "Personal Assistant Swarm",
        "description": "Research → summarise → execute tasks → report back, all in one flow.",
        "agents": ["research", "executor", "analyst"],
        "prompt_template": (
            "Complete the following personal task: {topic}. "
            "Research what is needed, execute the steps, and summarise results."
        ),
    },
    {
        "name": "Content Factory",
        "description": "Topic research → multi-format content generation → distribution scheduling → analytics.",
        "agents": ["research", "content", "executor", "analyst"],
        "prompt_template": (
            "Create a full content package about: {topic}. "
            "Research the topic deeply, generate blog post + social snippets + email newsletter, "
            "schedule distribution, and track engagement."
        ),
    },
]


async def init_db() -> None:
    """Run schema + seed presets (safe to call every startup)."""
    try:
        # Supabase doesn't expose raw SQL via the REST client; use rpc if you
        # have a custom function, or rely on migrations in production.
        # We log the expected schema and seed presets via upsert.
        logger.info("Seeding swarm presets…")
        for preset in DEFAULT_PRESETS:
            (_client.table("swarm_presets")
             .upsert(preset, on_conflict="name")
             .execute())
        logger.success("DB initialised.")
    except Exception as exc:
        logger.warning(f"DB init warning (tables may not exist yet): {exc}")


# ──────────────────────────────────────────────────────────────────────────────
# User helpers
# ──────────────────────────────────────────────────────────────────────────────

async def upsert_user(telegram_id: int, username: str | None, first_name: str | None) -> dict:
    data = {
        "telegram_id": telegram_id,
        "username": username,
        "first_name": first_name,
    }
    res = await _run_sync(
        lambda: _client.table("users").upsert(data, on_conflict="telegram_id").execute()
    )
    return res.data[0] if res.data else {}


async def get_user(telegram_id: int) -> dict | None:
    res = await _run_sync(
        lambda: (
            _client.table("users")
            .select("*")
            .eq("telegram_id", telegram_id)
            .maybe_single()
            .execute()
        )
    )
    return res.data


async def set_subscription(telegram_id: int, months: int = 1) -> dict:
    expires = datetime.now(timezone.utc) + timedelta(days=30 * months)
    data = {
        "telegram_id": telegram_id,
        "subscription_status": "pro",
        "subscription_expires": expires.isoformat(),
    }
    res = await _run_sync(
        lambda: _client.table("users").upsert(data, on_conflict="telegram_id").execute()
    )
    return res.data[0] if res.data else {}


async def is_pro(telegram_id: int) -> bool:
    user = await get_user(telegram_id)
    if not user:
        return False
    if user.get("subscription_status") != "pro":
        return False
    expires_raw = user.get("subscription_expires")
    if expires_raw:
        expires = datetime.fromisoformat(expires_raw)
        if expires < datetime.now(timezone.utc):
            # Expired — downgrade silently
            await _run_sync(
                lambda: (
                    _client.table("users")
                    .update({"subscription_status": "expired"})
                    .eq("telegram_id", telegram_id)
                    .execute()
                )
            )
            return False
    return True


async def all_users() -> list[dict]:
    res = await _run_sync(
        lambda: _client.table("users").select("*").order("created_at", desc=True).execute()
    )
    return res.data or []


# ──────────────────────────────────────────────────────────────────────────────
# Agent conversation log
# ──────────────────────────────────────────────────────────────────────────────

async def log_message(
    from_bot: str,
    message_text: str,
    *,
    to_bot: str | None = None,
    chat_id: int | None = None,
    message_id: int | None = None,
    task_id: str | None = None,
) -> None:
    data = {
        "from_bot": from_bot,
        "to_bot": to_bot,
        "message_text": message_text[:4000],
        "chat_id": chat_id,
        "message_id": message_id,
        "task_id": task_id,
    }
    try:
        await _run_sync(
            lambda: _client.table("agent_conversations").insert(data).execute()
        )
    except Exception as exc:
        logger.warning(f"Could not log message: {exc}")


async def recent_logs(limit: int = 50) -> list[dict]:
    res = await _run_sync(
        lambda: (
            _client.table("agent_conversations")
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
    )
    return list(reversed(res.data or []))


# ──────────────────────────────────────────────────────────────────────────────
# Hidden group
# ──────────────────────────────────────────────────────────────────────────────

async def save_hidden_group(chat_id: int, chat_title: str) -> None:
    await _run_sync(
        lambda: _client.table("hidden_group").upsert(
            {"chat_id": chat_id, "chat_title": chat_title},
            on_conflict="chat_id",
        ).execute()
    )


async def get_hidden_group() -> dict | None:
    res = await _run_sync(
        lambda: (
            _client.table("hidden_group")
            .select("*")
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
    )
    return res.data[0] if res.data else None


# ──────────────────────────────────────────────────────────────────────────────
# Presets
# ──────────────────────────────────────────────────────────────────────────────

async def get_presets() -> list[dict]:
    res = await _run_sync(
        lambda: _client.table("swarm_presets").select("*").execute()
    )
    return res.data or []


async def get_preset(name: str) -> dict | None:
    res = await _run_sync(
        lambda: (
            _client.table("swarm_presets")
            .select("*")
            .eq("name", name)
            .maybe_single()
            .execute()
        )
    )
    return res.data

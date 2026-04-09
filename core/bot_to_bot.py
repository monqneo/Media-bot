"""Bot-to-Bot Communication utilities.

How it works
────────────
All five bots are members of a single hidden private supergroup
(HIDDEN_GROUP_ID).  The Orchestrator posts a task message that
@-mentions one or more agent bots.  Each agent bot:

  1. Reads the message via its own getUpdates / webhook.
  2. Checks whether the message mentions its username.
  3. Processes the task.
  4. Replies in the same group, @-mentioning the next agent or
     the Orchestrator.

Loop-prevention
───────────────
• Agents never react to their own messages.
• A per-bot rate-limiter enforces ≥ 2 s between outgoing messages.
• A sliding window of recently seen message IDs is kept in memory so
  the same update is never processed twice.

Bot-to-Bot Communication Mode (BotFather — April 2026)
───────────────────────────────────────────────────────
By default Telegram does NOT forward messages between bots.
You MUST enable "Bot-to-Bot Communication" for EVERY bot via
@BotFather → Your bot → Bot Settings → Bot-to-Bot Communication → Enable.
Without this the group messages from other bots will be silently dropped.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque
from typing import Any

from aiogram import Bot
from aiogram.types import Message
from loguru import logger

from core import supabase_client as db
from core.config import get_settings

_settings = get_settings()

# ── Rate limiter ──────────────────────────────────────────────────────────────

class _RateLimiter:
    """Per-bot token-bucket (1 message per rate_limit_seconds)."""

    def __init__(self) -> None:
        self._last_sent: dict[str, float] = {}
        self._lock = asyncio.Lock()

    async def acquire(self, bot_username: str) -> None:
        async with self._lock:
            now = time.monotonic()
            last = self._last_sent.get(bot_username, 0.0)
            wait = _settings.rate_limit_seconds - (now - last)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_sent[bot_username] = time.monotonic()


_rate_limiter = _RateLimiter()

# ── Seen-message dedup ────────────────────────────────────────────────────────

_SEEN_MAX = 1000

class _SeenMessages:
    def __init__(self) -> None:
        self._seen: deque[int] = deque(maxlen=_SEEN_MAX)

    def already_seen(self, message_id: int) -> bool:
        return message_id in self._seen

    def mark(self, message_id: int) -> None:
        self._seen.append(message_id)


_seen = _SeenMessages()

# ── Public helpers ────────────────────────────────────────────────────────────

def is_own_message(message: Message, own_username: str) -> bool:
    """Return True if the message was sent by this bot itself."""
    sender = message.from_user
    if sender is None:
        return False
    return (sender.username or "").lower() == own_username.lower()


def mentions_me(message: Message, my_username: str) -> bool:
    """Return True if the message text contains @my_username (case-insensitive)."""
    text = (message.text or message.caption or "").lower()
    return f"@{my_username.lower()}" in text


def should_process(message: Message, own_username: str) -> bool:
    """Central guard: skip own messages and duplicates."""
    if is_own_message(message, own_username):
        return False
    msg_id = message.message_id
    if _seen.already_seen(msg_id):
        return False
    _seen.mark(msg_id)
    return True


async def send_agent_message(
    bot: Bot,
    chat_id: int,
    text: str,
    *,
    sender_username: str,
    reply_to_message_id: int | None = None,
    task_id: str | None = None,
    to_bot: str | None = None,
    parse_mode: str = "HTML",
) -> Message | None:
    """Rate-limited wrapper around bot.send_message that also logs to Supabase."""
    await _rate_limiter.acquire(sender_username)
    try:
        sent: Message = await bot.send_message(
            chat_id=chat_id,
            text=text,
            reply_to_message_id=reply_to_message_id,
            parse_mode=parse_mode,
        )
        await db.log_message(
            from_bot=sender_username,
            message_text=text,
            to_bot=to_bot,
            chat_id=chat_id,
            message_id=sent.message_id,
            task_id=task_id,
        )
        return sent
    except Exception as exc:
        logger.error(f"[{sender_username}] Failed to send message: {exc}")
        return None


def new_task_id() -> str:
    return uuid.uuid4().hex[:12]


# ── Task routing helpers ──────────────────────────────────────────────────────

async def dispatch_task(
    orchestrator_bot: Bot,
    hidden_group_id: int,
    task: str,
    *,
    first_agent_username: str,
    task_id: str | None = None,
    orchestrator_username: str,
) -> str:
    """Post the initial task message to the hidden group, mentioning the first agent."""
    task_id = task_id or new_task_id()
    text = (
        f"🔄 <b>New Task</b> [<code>{task_id}</code>]\n\n"
        f"@{first_agent_username} please handle:\n\n"
        f"{task}"
    )
    await send_agent_message(
        orchestrator_bot,
        hidden_group_id,
        text,
        sender_username=orchestrator_username,
        task_id=task_id,
        to_bot=first_agent_username,
    )
    return task_id


async def forward_result(
    agent_bot: Bot,
    hidden_group_id: int,
    result: str,
    *,
    next_agent_username: str | None,
    sender_username: str,
    reply_to_message_id: int,
    task_id: str,
    final: bool = False,
) -> None:
    """Agent posts its result and optionally hands off to the next agent."""
    if final or not next_agent_username:
        prefix = "✅ <b>Task Complete</b>"
    else:
        prefix = f"➡️ @{next_agent_username}"

    text = f"{prefix} [<code>{task_id}</code>]\n\n{result}"
    await send_agent_message(
        agent_bot,
        hidden_group_id,
        text,
        sender_username=sender_username,
        reply_to_message_id=reply_to_message_id,
        task_id=task_id,
        to_bot=next_agent_username,
    )


# ── Preset runner ─────────────────────────────────────────────────────────────

PIPELINE: list[str] = []  # populated at runtime from settings


def get_pipeline(settings: Any) -> list[str]:
    """Return the ordered list of agent usernames for a full swarm run."""
    return [
        settings.research.username,
        settings.content.username,
        settings.executor.username,
        settings.analyst.username,
    ]

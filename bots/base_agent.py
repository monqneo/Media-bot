"""Base class for all specialized agent bots.

Each agent:
  • Polls Telegram for updates (long-polling, no webhook needed locally).
  • Listens only inside the hidden supergroup.
  • Responds only to messages that @-mention its username.
  • Never processes its own messages.
  • Respects the global rate-limiter.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

from aiogram import Bot, Dispatcher, Router, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import Message
from loguru import logger

from core import bot_to_bot as b2b
from core.config import AgentInfo, get_settings

_settings = get_settings()


class BaseAgent(ABC):
    """Minimal async agent skeleton."""

    def __init__(self, info: AgentInfo) -> None:
        self.info = info
        self.bot = Bot(
            token=info.token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        self.dp = Dispatcher()
        self._router = Router(name=info.label)
        self.dp.include_router(self._router)
        self._register_handlers()

    # ── Subclasses implement this ─────────────────────────────────────────

    @abstractmethod
    async def process_task(
        self,
        task_text: str,
        *,
        message: Message,
        task_id: str | None,
    ) -> str:
        """Return the agent's result as a plain string."""

    # ── Fixed pipeline position ───────────────────────────────────────────

    @property
    def next_agent_username(self) -> str | None:
        """Return the username of the next agent in the pipeline, or None."""
        pipeline = b2b.get_pipeline(_settings)
        try:
            idx = pipeline.index(self.info.username)
            return pipeline[idx + 1]
        except (ValueError, IndexError):
            return None

    # ── Internal ──────────────────────────────────────────────────────────

    def _register_handlers(self) -> None:
        @self._router.message(
            F.chat.type.in_({"group", "supergroup"}),
        )
        async def on_group_message(message: Message) -> None:
            # Ignore own messages and duplicates
            if not b2b.should_process(message, self.info.username):
                return
            # Only act on messages that mention us
            if not b2b.mentions_me(message, self.info.username):
                return

            text = (message.text or message.caption or "").strip()
            # Extract task_id from format [<code_id>] if present
            task_id: str | None = None
            if "[" in text and "]" in text:
                try:
                    task_id = text[text.index("[") + 1 : text.index("]")]
                except ValueError:
                    pass

            logger.info(f"[{self.info.label}] Processing task {task_id}: {text[:80]}…")

            try:
                result = await self.process_task(
                    text, message=message, task_id=task_id
                )
            except Exception as exc:
                logger.error(f"[{self.info.label}] Task error: {exc}")
                result = f"⚠️ Error during processing: {exc}"

            hidden_group_id = await self._get_hidden_group_id()
            if hidden_group_id is None:
                logger.warning(f"[{self.info.label}] No hidden group configured, skipping reply.")
                return

            is_final = self.next_agent_username is None
            await b2b.forward_result(
                self.bot,
                hidden_group_id,
                result,
                next_agent_username=self.next_agent_username,
                sender_username=self.info.username,
                reply_to_message_id=message.message_id,
                task_id=task_id or b2b.new_task_id(),
                final=is_final,
            )

    async def _get_hidden_group_id(self) -> int | None:
        if _settings.hidden_group_id:
            return _settings.hidden_group_id
        from core import supabase_client as db
        row = await db.get_hidden_group()
        return row["chat_id"] if row else None

    async def run(self) -> None:
        """Start long-polling (blocks until cancelled)."""
        logger.info(f"Starting {self.info.label} (@{self.info.username})…")
        try:
            await self.dp.start_polling(self.bot, allowed_updates=["message"])
        finally:
            await self.bot.session.close()

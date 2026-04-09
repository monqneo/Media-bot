"""Orchestrator Bot — the user-facing entry point.

Commands
────────
/start          — welcome & onboarding
/pro            — show Stars payment invoice
/status         — subscription status
/swarm <task>   — dispatch a task to the agent pipeline (Pro only)
/presets        — list & activate swarm presets
/setup_group    — register current group as the hidden swarm group (admin only)
/help           — usage guide
"""

from __future__ import annotations

import asyncio

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    PreCheckoutQuery,
)
from loguru import logger

from core import bot_to_bot as b2b
from core import supabase_client as db
from core.config import get_settings
from core.payments import handle_pre_checkout, handle_successful_payment, send_pro_invoice

_settings = get_settings()

bot = Bot(
    token=_settings.orchestrator.token,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = Dispatcher()
router = Router(name="orchestrator")
dp.include_router(router)


# ── /start ────────────────────────────────────────────────────────────────────

@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    user = message.from_user
    if user:
        await db.upsert_user(user.id, user.username, user.first_name)

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🌟 Unlock Pro — 120 Stars",
            callback_data="buy_pro",
        )],
        [InlineKeyboardButton(text="📖 Setup Guide", callback_data="show_setup")],
        [InlineKeyboardButton(text="⚡ View Presets", callback_data="show_presets")],
    ])
    await message.answer(
        "👋 <b>Welcome to Telegram Agent Swarm Pro!</b>\n\n"
        "I orchestrate a swarm of 4 specialised AI agents that collaborate "
        "inside a hidden Telegram group to complete complex tasks.\n\n"
        "<b>Agents:</b>\n"
        "  🔬 Research Agent — gathers information\n"
        "  ✍️ Content Agent — creates compelling copy\n"
        "  ⚡ Executor Agent — carries out actions\n"
        "  📊 Analyst Agent — measures & reports\n\n"
        "Unlock the full swarm with <b>120 Telegram Stars</b>.",
        reply_markup=kb,
    )


# ── /help ─────────────────────────────────────────────────────────────────────

@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "<b>Commands</b>\n\n"
        "/start — Welcome screen\n"
        "/pro — Unlock Pro (120 Stars)\n"
        "/status — Your subscription status\n"
        "/swarm &lt;task&gt; — Run the full agent swarm (Pro)\n"
        "/presets — Choose a ready-made workflow (Pro)\n"
        "/setup_group — Register this group as the swarm group\n"
        "/help — This message"
    )


# ── /pro ──────────────────────────────────────────────────────────────────────

@router.message(Command("pro"))
async def cmd_pro(message: Message) -> None:
    await send_pro_invoice(bot, message.chat.id)


@router.callback_query(F.data == "buy_pro")
async def cb_buy_pro(query: CallbackQuery) -> None:
    await query.answer()
    await send_pro_invoice(bot, query.message.chat.id)  # type: ignore[union-attr]


# ── Payments ──────────────────────────────────────────────────────────────────

@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    await handle_pre_checkout(query)


@router.message(F.successful_payment)
async def successful_payment(message: Message) -> None:
    await handle_successful_payment(message)


# ── /status ───────────────────────────────────────────────────────────────────

@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    user = message.from_user
    if not user:
        return
    pro = await db.is_pro(user.id)
    row = await db.get_user(user.id)
    expires = ""
    if row and row.get("subscription_expires"):
        expires = f"\nExpires: <b>{row['subscription_expires'][:10]}</b>"
    status_emoji = "✅ Pro" if pro else "🔓 Free"
    await message.answer(
        f"<b>Subscription: {status_emoji}</b>{expires}\n\n"
        + ("Use /swarm &lt;task&gt; to start the swarm!" if pro
           else "Use /pro to unlock for 120 Stars.")
    )


# ── /swarm ────────────────────────────────────────────────────────────────────

@router.message(Command("swarm"))
async def cmd_swarm(message: Message) -> None:
    user = message.from_user
    if not user:
        return

    if not await db.is_pro(user.id):
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="🌟 Unlock Pro — 120 Stars", callback_data="buy_pro")
        ]])
        await message.answer(
            "⚡ The agent swarm is a <b>Pro feature</b>.\n"
            "Unlock it for 120 Telegram Stars.",
            reply_markup=kb,
        )
        return

    task = (message.text or "").split(maxsplit=1)
    if len(task) < 2 or not task[1].strip():
        await message.answer(
            "Usage: /swarm &lt;your task description&gt;\n\n"
            "Example: <code>/swarm Write a marketing campaign for my SaaS product</code>"
        )
        return

    task_text = task[1].strip()
    hidden_group_id = await _resolve_hidden_group()
    if not hidden_group_id:
        await message.answer(
            "⚠️ Hidden swarm group not configured yet.\n"
            "Add all 5 bots to a private supergroup and run /setup_group there."
        )
        return

    pipeline = b2b.get_pipeline(_settings)
    first_agent = pipeline[0] if pipeline else None
    if not first_agent:
        await message.answer("⚠️ No agents configured.")
        return

    task_id = await b2b.dispatch_task(
        bot,
        hidden_group_id,
        task_text,
        first_agent_username=first_agent,
        orchestrator_username=_settings.orchestrator.username,
    )

    await message.answer(
        f"🚀 <b>Swarm dispatched!</b>\n\n"
        f"Task ID: <code>{task_id}</code>\n"
        f"First agent: @{first_agent}\n\n"
        f"The agents will collaborate in the hidden group. "
        f"Check the <a href='http://localhost:8000/logs'>dashboard</a> for live logs."
    )


# ── /presets ──────────────────────────────────────────────────────────────────

@router.message(Command("presets"))
@router.callback_query(F.data == "show_presets")
async def cmd_presets(event: Message | CallbackQuery) -> None:
    message = event if isinstance(event, Message) else event.message
    if isinstance(event, CallbackQuery):
        await event.answer()

    presets = await db.get_presets()
    if not presets:
        await message.answer("No presets found.")  # type: ignore[union-attr]
        return

    buttons = [
        [InlineKeyboardButton(
            text=p["name"],
            callback_data=f"preset:{p['name'][:32]}",
        )]
        for p in presets
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    await message.answer(  # type: ignore[union-attr]
        "⚡ <b>Swarm Presets</b>\n\nChoose a ready-made workflow:",
        reply_markup=kb,
    )


@router.callback_query(F.data.startswith("preset:"))
async def cb_activate_preset(query: CallbackQuery) -> None:
    await query.answer()
    user = query.from_user
    if not user:
        return

    if not await db.is_pro(user.id):
        await query.message.answer(  # type: ignore[union-attr]
            "⚠️ Presets require a Pro subscription."
        )
        return

    preset_name = query.data.split(":", 1)[1]  # type: ignore[union-attr]
    preset = await db.get_preset(preset_name)
    if not preset:
        await query.message.answer("Preset not found.")  # type: ignore[union-attr]
        return

    await query.message.answer(  # type: ignore[union-attr]
        f"<b>{preset['name']}</b>\n\n"
        f"{preset['description']}\n\n"
        "Reply with your specific topic/context and I'll kick off the swarm.\n"
        "Or use: /swarm " + preset["prompt_template"].replace("{topic}", "&lt;your topic&gt;")
    )


# ── /setup_group ──────────────────────────────────────────────────────────────

@router.message(Command("setup_group"))
async def cmd_setup_group(message: Message) -> None:
    """Register the group where this command is sent as the hidden swarm group."""
    chat = message.chat
    if chat.type not in ("group", "supergroup"):
        await message.answer("Run this command inside the hidden supergroup.")
        return

    await db.save_hidden_group(chat.id, chat.title or "Hidden Swarm Group")
    await message.answer(
        f"✅ <b>Hidden group registered!</b>\n\n"
        f"Chat ID: <code>{chat.id}</code>\n"
        f"Title: {chat.title}\n\n"
        "All agent bots must be admins in this group with 'Post Messages' permission.\n"
        "Remember to enable <b>Bot-to-Bot Communication Mode</b> via @BotFather for each bot."
    )
    logger.success(f"Hidden group set: {chat.id} ({chat.title})")


# ── show_setup callback ───────────────────────────────────────────────────────

@router.callback_query(F.data == "show_setup")
async def cb_show_setup(query: CallbackQuery) -> None:
    await query.answer()
    await query.message.answer(  # type: ignore[union-attr]
        "<b>Quick Setup Guide</b>\n\n"
        "1️⃣ Create 5 bots via @BotFather\n"
        "2️⃣ For each bot: Settings → Bot-to-Bot Communication → Enable\n"
        "3️⃣ Create a private supergroup; add all 5 bots as admins\n"
        "4️⃣ Send /setup_group inside that supergroup\n"
        "5️⃣ Fill in your .env and start the bots\n\n"
        "Full guide: see the project README.md"
    )


# ── Entry point ───────────────────────────────────────────────────────────────

async def _resolve_hidden_group() -> int | None:
    if _settings.hidden_group_id:
        return _settings.hidden_group_id
    row = await db.get_hidden_group()
    return row["chat_id"] if row else None


async def run() -> None:
    logger.info(f"Starting Orchestrator (@{_settings.orchestrator.username})…")
    try:
        await dp.start_polling(bot, allowed_updates=["message", "callback_query", "pre_checkout_query"])
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(run())

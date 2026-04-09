"""Telegram Stars (XTR) payment helpers."""

from __future__ import annotations

from aiogram import Bot
from aiogram.types import LabeledPrice, Message, PreCheckoutQuery, SuccessfulPayment
from loguru import logger

from core import supabase_client as db
from core.config import get_settings

_settings = get_settings()


async def send_pro_invoice(bot: Bot, chat_id: int) -> None:
    """Send a Telegram Stars invoice for the Pro subscription."""
    await bot.send_invoice(
        chat_id=chat_id,
        title="Telegram Agent Swarm Pro",
        description=(
            "Unlock the full 4-agent AI swarm for 30 days.\n"
            "Includes: Research · Content · Executor · Analyst agents + "
            "5 ready-made presets."
        ),
        payload="pro_subscription_30d",
        currency="XTR",          # Telegram Stars
        prices=[LabeledPrice(label="Pro — 30 days", amount=_settings.pro_stars_price)],
        # Stars invoices must NOT have a provider_token
        provider_token="",
    )


async def handle_pre_checkout(query: PreCheckoutQuery) -> None:
    """Auto-approve all pre-checkout queries (Stars payments are instant)."""
    await query.answer(ok=True)
    logger.info(f"Pre-checkout approved for user {query.from_user.id}")


async def handle_successful_payment(message: Message) -> None:
    """Activate Pro subscription after a successful Stars payment."""
    payment: SuccessfulPayment = message.successful_payment  # type: ignore[assignment]
    user = message.from_user
    if user is None:
        return

    stars_paid = payment.total_amount  # e.g. 120
    payload = payment.invoice_payload

    logger.success(
        f"Payment received: {stars_paid} XTR from user {user.id} "
        f"(payload={payload})"
    )

    await db.upsert_user(user.id, user.username, user.first_name)
    await db.set_subscription(user.id, months=1)

    await message.answer(
        "🌟 <b>Pro activated!</b>\n\n"
        f"Thank you for {stars_paid} Stars.\n"
        "Your full 4-agent swarm is now unlocked for <b>30 days</b>.\n\n"
        "Use /swarm &lt;task&gt; to kick off a full swarm run, "
        "or /presets to choose a ready-made workflow.",
        parse_mode="HTML",
    )

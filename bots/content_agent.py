"""Content Agent — second in the pipeline.

Takes the research report and produces multi-format content:
blog headline, social snippets, and email subject line.

Replace the stub inside process_task() with a real LLM API call
(e.g. Claude API, OpenAI) for production-quality output.
"""

from __future__ import annotations

import asyncio
import textwrap

from aiogram.types import Message
from loguru import logger

from bots.base_agent import BaseAgent
from core.config import get_settings

_settings = get_settings()


class ContentAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(_settings.content)

    async def process_task(
        self,
        task_text: str,
        *,
        message: Message,
        task_id: str | None,
    ) -> str:
        logger.info(f"[ContentAgent] task_id={task_id}")

        # ── Stub: replace with real LLM call ─────────────────────────────
        # e.g.: content = await claude_api.generate(research_report=task_text)
        await asyncio.sleep(1)

        content_package = textwrap.dedent("""
            ✍️ <b>Content Package</b>

            <b>Blog Headline:</b>
            "How AI Automation Is Saving Teams 10+ Hours a Week — Real Numbers"

            <b>LinkedIn Post:</b>
            We just cut our workflow time by 40% using an AI agent swarm.
            Here's exactly how we did it 👇
            [thread continues…]

            <b>Twitter/X Thread Hook:</b>
            The future of productivity isn't working harder.
            It's deploying a swarm of AI agents that never sleep. 🧵

            <b>Email Subject Lines (A/B test):</b>
            A: "Your competitors are already using AI agents. Are you?"
            B: "Save 10 hours this week — here's the playbook"

            <b>CTA:</b>
            "Start your free trial → [link]"

            <i>(Replace this stub with a real LLM integration.)</i>
        """).strip()

        return content_package


async def run() -> None:
    agent = ContentAgent()
    await agent.run()


if __name__ == "__main__":
    asyncio.run(run())

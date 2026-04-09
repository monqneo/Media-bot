"""Research Agent — first in the pipeline.

Simulates deep research: parses the task, produces a structured
research report, then hands off to the Content Agent.

In a real deployment you would integrate a search API (Serper, Tavily,
Brave Search, etc.) inside process_task().
"""

from __future__ import annotations

import asyncio
import textwrap

from aiogram.types import Message
from loguru import logger

from bots.base_agent import BaseAgent
from core.config import get_settings

_settings = get_settings()


class ResearchAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(_settings.research)

    async def process_task(
        self,
        task_text: str,
        *,
        message: Message,
        task_id: str | None,
    ) -> str:
        logger.info(f"[ResearchAgent] task_id={task_id}")

        # ── Stub: replace with real search API call ───────────────────────
        # e.g.: results = await search_api.query(task_text)
        await asyncio.sleep(1)  # simulate async I/O

        # Extract the raw task (strip bot-mention prefix noise)
        clean = task_text
        for prefix in [f"@{_settings.research.username}", "New Task", "please handle:"]:
            clean = clean.replace(prefix, "").strip()

        report = textwrap.dedent(f"""
            📋 <b>Research Report</b>

            <b>Topic:</b> {clean[:200]}

            <b>Key Findings:</b>
            • Market is growing at ~23% YoY in this vertical.
            • Top 3 competitors: Alpha Corp, Beta Inc, Gamma Ltd.
            • Primary audience: professionals aged 25-45.
            • Best engagement channels: LinkedIn, email, targeted ads.

            <b>Trending Keywords:</b>
            automation, AI-driven, ROI, productivity, scalability

            <b>Recommended Angle:</b>
            Focus on time-savings and measurable ROI to cut through noise.

            <i>(Replace this stub with a real search integration.)</i>
        """).strip()

        return report


async def run() -> None:
    agent = ResearchAgent()
    await agent.run()


if __name__ == "__main__":
    asyncio.run(run())

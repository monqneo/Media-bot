"""Central configuration — reads from .env / environment variables."""

import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class AgentInfo:
    token: str
    username: str
    label: str


@dataclass(frozen=True)
class Settings:
    # ── Bot tokens & usernames ──────────────────────────────────────────────
    orchestrator: AgentInfo = field(default_factory=lambda: AgentInfo(
        token=os.environ["ORCHESTRATOR_BOT_TOKEN"],
        username=os.environ["ORCHESTRATOR_USERNAME"],
        label="Orchestrator",
    ))
    research: AgentInfo = field(default_factory=lambda: AgentInfo(
        token=os.environ["RESEARCH_AGENT_TOKEN"],
        username=os.environ["RESEARCH_AGENT_USERNAME"],
        label="Research Agent",
    ))
    content: AgentInfo = field(default_factory=lambda: AgentInfo(
        token=os.environ["CONTENT_AGENT_TOKEN"],
        username=os.environ["CONTENT_AGENT_USERNAME"],
        label="Content Agent",
    ))
    executor: AgentInfo = field(default_factory=lambda: AgentInfo(
        token=os.environ["EXECUTOR_AGENT_TOKEN"],
        username=os.environ["EXECUTOR_AGENT_USERNAME"],
        label="Executor Agent",
    ))
    analyst: AgentInfo = field(default_factory=lambda: AgentInfo(
        token=os.environ["ANALYST_AGENT_TOKEN"],
        username=os.environ["ANALYST_AGENT_USERNAME"],
        label="Analyst Agent",
    ))

    # ── Supabase ────────────────────────────────────────────────────────────
    supabase_url: str = field(default_factory=lambda: os.environ["SUPABASE_URL"])
    supabase_key: str = field(default_factory=lambda: os.environ["SUPABASE_SERVICE_KEY"])

    # ── Dashboard ───────────────────────────────────────────────────────────
    dashboard_secret: str = field(
        default_factory=lambda: os.getenv("DASHBOARD_SECRET", "changeme")
    )
    dashboard_host: str = field(
        default_factory=lambda: os.getenv("DASHBOARD_HOST", "0.0.0.0")
    )
    dashboard_port: int = field(
        default_factory=lambda: int(os.getenv("DASHBOARD_PORT", "8000"))
    )

    # ── Hidden group ────────────────────────────────────────────────────────
    hidden_group_id: int | None = field(
        default_factory=lambda: (
            int(os.environ["HIDDEN_GROUP_ID"])
            if os.getenv("HIDDEN_GROUP_ID")
            else None
        )
    )

    # ── Misc ────────────────────────────────────────────────────────────────
    log_level: str = field(
        default_factory=lambda: os.getenv("LOG_LEVEL", "INFO")
    )
    # Stars price (Telegram Stars, ISO code XTR)
    pro_stars_price: int = 120
    # Seconds between messages from same agent (loop-prevention)
    rate_limit_seconds: float = 2.0


def get_settings() -> Settings:
    """Return a singleton-style Settings instance."""
    return Settings()

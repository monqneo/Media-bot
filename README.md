# Telegram Agent Swarm Pro — Bot-to-Bot + Stars Edition v2

A production-ready Python project that deploys **5 Telegram bots** working as a coordinated AI swarm. Bots communicate natively via Telegram's **Bot-to-Bot Communication** feature (enabled in @BotFather, April 2026). Monetised with **Telegram Stars (120 ⭐)**.

---

## Architecture

```
User ──▶ Orchestrator Bot ──▶ Hidden Supergroup
                                    │
                    ┌───────────────┼───────────────────┐
                    ▼               ▼                   ▼
             Research Agent   Content Agent    Executor Agent
                    │               │                   │
                    └───────────────┴───────────────────┘
                                    │
                             Analyst Agent
                                    │
                    ◀───── Final report ──────────────────
```

| Component | Description |
|-----------|-------------|
| **Orchestrator** | User-facing bot. Handles `/start`, `/pro`, `/swarm`, `/presets`. Dispatches tasks. |
| **Research Agent** | First in pipeline. Gathers and structures information. |
| **Content Agent** | Creates multi-format content from research. |
| **Executor Agent** | Schedules, posts, and triggers actions. |
| **Analyst Agent** | Aggregates results, forecasts KPIs, delivers final report. |
| **FastAPI Dashboard** | Dark-theme web UI: stats, live SSE logs, preset launcher. |

---

## Tech Stack

- **Python 3.11+**
- **aiogram 3.13+** — async Telegram Bot API wrapper
- **Supabase 2.x** — Postgres database (users, logs, presets)
- **FastAPI + Jinja2 + HTMX + Tailwind CSS** — dashboard
- **loguru** — structured logging
- **Docker + docker-compose** — one-command deployment

---

## Prerequisites

1. Python 3.11+ or Docker
2. A [Supabase](https://supabase.com) project (free tier is fine)
3. Telegram account to create bots via @BotFather

---

## Step-by-Step Setup

### 1. Clone the repo

```bash
git clone <repo-url>
cd telegram-agent-swarm-pro
```

### 2. Create 5 bots via @BotFather

Open Telegram → search **@BotFather** → send `/newbot` **five times**.

Save each token:

| Bot | .env variable |
|-----|---------------|
| OrchestratorBot | `ORCHESTRATOR_BOT_TOKEN` |
| ResearchAgentBot | `RESEARCH_AGENT_TOKEN` |
| ContentAgentBot | `CONTENT_AGENT_TOKEN` |
| ExecutorAgentBot | `EXECUTOR_AGENT_TOKEN` |
| AnalystAgentBot | `ANALYST_AGENT_TOKEN` |

### 3. Enable Bot-to-Bot Communication *(critical!)*

> **New feature — April 2026.** Without this, Telegram silently drops messages between bots in groups.

For **each of the 5 bots**:

1. Send `/mybots` to @BotFather
2. Select the bot
3. **Bot Settings → Bot-to-Bot Communication → Enable**
4. Confirm

### 4. Create the hidden supergroup

1. Create a **private supergroup** in Telegram (New Group → make it a supergroup by enabling topics or from group settings).
2. Add all 5 bots as **Administrators** (minimum permissions: Post Messages + Read Messages).
3. Keep this group hidden from users — it's internal.

### 5. Configure the database

Open your [Supabase SQL editor](https://app.supabase.com) and run:

```sql
create table if not exists users (
  id                   bigserial primary key,
  telegram_id          bigint unique not null,
  username             text,
  first_name           text,
  subscription_status  text not null default 'free',
  subscription_expires timestamptz,
  created_at           timestamptz not null default now()
);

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

create table if not exists swarm_presets (
  id               bigserial primary key,
  name             text unique not null,
  description      text,
  agents           text[],
  prompt_template  text,
  created_at       timestamptz not null default now()
);

create table if not exists hidden_group (
  id          bigserial primary key,
  chat_id     bigint not null,
  chat_title  text,
  created_at  timestamptz not null default now()
);
```

### 6. Configure environment variables

```bash
cp .env.example .env
# Edit .env with your tokens, usernames, and Supabase credentials
```

### 7. Register the hidden group

Start the project (step 8), then send `/setup_group` **inside your hidden supergroup**. This saves the chat ID so all bots know where to communicate.

### 8. Run

#### Local

```bash
pip install -r requirements.txt
python main.py
```

Dashboard → http://localhost:8000

#### Docker

```bash
docker-compose up --build -d
docker-compose logs -f
```

### 9. Test

In a private chat with your OrchestratorBot:

```
/start
/pro           # pay 120 Stars to unlock
/swarm Write a marketing campaign for my new SaaS product
```

Watch the live logs at **http://localhost:8000/logs**.

---

## Project Structure

```
.
├── main.py                  # FastAPI app + all bots launched as async tasks
├── bots/
│   ├── base_agent.py        # Shared base class (loop-prevention, routing, rate-limit)
│   ├── orchestrator.py      # User-facing bot + payments
│   ├── research_agent.py    # Research agent
│   ├── content_agent.py     # Content agent
│   ├── executor_agent.py    # Executor agent
│   └── analyst_agent.py     # Analyst agent
├── core/
│   ├── config.py            # Settings (reads .env)
│   ├── supabase_client.py   # All DB operations
│   ├── bot_to_bot.py        # Rate-limiter, dedup, send helpers
│   └── payments.py          # Telegram Stars invoice + handler
├── templates/               # Jinja2 HTML (Tailwind + HTMX)
│   ├── base.html
│   ├── index.html
│   ├── dashboard.html
│   ├── logs.html
│   ├── agents.html
│   └── setup.html
├── static/
│   └── app.css
├── requirements.txt
├── .env.example
├── Dockerfile
└── docker-compose.yml
```

---

## Telegram Stars Payment

The project uses `currency="XTR"` (Telegram Stars). To test payments:

1. Enable **test mode** in @BotFather: `/mybots → your bot → Bot Settings → Payments → Stripe TEST`.
2. In test mode, use Stripe's test card `4242 4242 4242 4242`.
3. Stars in test mode are free.

After a successful payment the bot calls `db.set_subscription()` which grants 30 days of Pro access.

---

## Deploy to Railway / Fly.io / VPS

### Railway (recommended, free tier)

```bash
# Install Railway CLI
curl -fsSL https://railway.app/install.sh | sh
railway login
railway init
railway up
# Set env vars in Railway dashboard → Variables
```

### Fly.io

```bash
fly auth login
fly launch --name agent-swarm-pro
fly secrets set ORCHESTRATOR_BOT_TOKEN=... SUPABASE_URL=... # etc.
fly deploy
```

### VPS (Ubuntu)

```bash
# Install Docker
curl -fsSL https://get.docker.com | sh
# Clone & configure
git clone <repo> && cd telegram-agent-swarm-pro
cp .env.example .env && nano .env
docker-compose up -d
```

---

## Customising the Agents

Each agent's `process_task()` method is a stub. Replace the `await asyncio.sleep(1)` stub with real integrations:

| Agent | Suggested integration |
|-------|-----------------------|
| Research | Tavily API, Serper, Brave Search, Perplexity |
| Content | Claude API (`claude-sonnet-4-6`), OpenAI |
| Executor | Buffer, Zapier webhooks, Mailchimp, Airtable |
| Analyst | Google Analytics 4, Mixpanel, custom SQL |

---

## Selling This Template

1. Record a **2-minute demo video** (Loom or OBS): show `/swarm` → watch agents collaborate in logs.
2. List on **Gumroad** at $17–$29 USD (1490–2490 RUB).
3. Suggested upsells:
   - Custom agent integrations (+$50)
   - Deployment setup call (+$99)
   - White-label license (+$299)

---

## FAQ

**Q: Why aren't bots receiving each other's messages?**
A: You must enable **Bot-to-Bot Communication** for every bot in @BotFather (Step 3 above). This is a per-bot setting introduced in April 2026.

**Q: Can I use webhooks instead of long-polling?**
A: Yes. Replace `dp.start_polling(bot)` with `dp.start_webhook(...)` in each bot. You'll need a public HTTPS URL (ngrok locally, or a cloud provider).

**Q: How do I add a real LLM?**
A: Install the `anthropic` package and call `anthropic.Anthropic().messages.create(...)` inside each agent's `process_task()`. Use the `claude-sonnet-4-6` model for best results.

**Q: Supabase free tier limits?**
A: Free tier gives 500 MB storage and 2 GB bandwidth/month — more than enough for a typical swarm deployment.

---

## License

MIT — free to use, modify, and sell.

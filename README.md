# Instagram AI Hub — everyday-user multi-account AI prototype

A modular FastAPI prototype for one central service managing up to 10 Instagram professional-account configurations. It uses a shared AI provider pool, a supervisor with specialist agent modules, per-account personas, per-person interaction history and compact evidence-aware memory, a basic dashboard and demo-mode scheduling.

**Product personality:** general-purpose everyday Instagram conversation. It understands photos and conversations about friends, family, food, travel, pets, celebrations, fashion, hobbies, school, work, entertainment and daily life. It does not assume users are interested in AI, ML or programming.

**Important status:** this is a local/demo prototype, not a production-ready Instagram integration. Demo messages are simulated and never sent to Instagram. Meta OAuth, production token vault, webhook-to-message mapping, live messaging adapter, production authentication and full worker hardening remain future work.

## Architecture

- FastAPI + SQLAlchemy.
- Main Supervisor routes tasks to Conversation, Memory, Vision and Community agents.
- Deterministic Python services handle scheduling, permissions, cooldowns and task status.
- One shared AI provider pool supports OpenAI-compatible HTTPS endpoints, priority ordering, optional vision models and bounded fallback.
- API keys added in the dashboard are encrypted at rest using `APP_ENCRYPTION_KEY`.
- Accounts and people are scoped separately; each account has its own persona and memory.
- PostgreSQL is recommended for hosting; SQLite is for local demo only.

## Run locally

Python 3.11+ recommended.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Generate an encryption key:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set the generated value as `APP_ENCRYPTION_KEY` in `.env`. Also set a long random `ADMIN_API_KEY`. You can either set `GROQ_API_KEY` as an environment fallback or add providers in the dashboard after startup.

```bash
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 and enter the admin key. Add a demo account, then simulate an inbound message. The scheduler processes due demo actions. Demo mode does not send Instagram messages.

API docs: http://127.0.0.1:8000/docs

## Shared provider pool

Use **Shared AI provider pool** in the dashboard to add a provider:

- Name
- HTTPS OpenAI-compatible base URL (Groq default: `https://api.groq.com/openai/v1`)
- Text model ID
- Optional vision model ID
- API key
- Priority (lower number is tried first)
- Daily local request budget

Enabled providers are attempted in priority order. If a provider fails, the pool can try the next configured provider. Authentication and permission errors are reported; transient failures and rate limits may fail over. Provider failover is for availability only and must never be used to evade a provider's free-tier quotas. Do not add duplicate keys/accounts to bypass limits. Check current provider documentation for model availability, vision capability and actual account limits.

Keys are encrypted in the database using Fernet. If `APP_ENCRYPTION_KEY` is lost or changed, stored provider keys cannot be decrypted. Back it up securely; never commit it to Git.

## Image support

The Vision Agent accepts already-authorized image bytes (JPEG, PNG, WebP; max 8 MB) and sends a base64 data URL to a configured vision-capable model. It produces a factual scene description for conversation context. The production Meta media downloader is not implemented; do not pass arbitrary URLs or scrape images. Implement SSRF protections before fetching authorized media URLs.

## Deployment

A `render.yaml` is included as a starting point. Use managed PostgreSQL and set `DATABASE_URL`, `ADMIN_API_KEY`, `APP_ENCRYPTION_KEY`, and optional provider settings in the host dashboard. Local SQLite on an ephemeral host filesystem is not durable. Free web services may sleep/restart; the included in-process scheduler is best-effort and not a reliable 24/7 worker. Use a durable queue plus a supported worker/cron service for production.

## Instagram limitations

The official Instagram API does not provide unrestricted access to every follower's private messages or timeline, arbitrary following, or arbitrary comments on third-party posts. This prototype deliberately rejects unsupported follow requests. Live features must use official OAuth, documented permissions, eligible inbound messaging, messaging windows, webhook validation and Meta App Review where required. Never use password automation or scraping to bypass restrictions.

## Files

- `docs/PROJECT_BRIEF.md` — updated architecture and requirements.
- `docs/AI_HANDOFF_PROMPT.md` — full copy/paste prompt for another coding AI.
- `app/agents/` — supervisor and specialist agents.
- `app/provider_pool.py` — shared model/provider pool and encrypted key handling.
- `app/templates/index.html` — admin prototype dashboard.

## Security warning

The current `X-Admin-Key` authentication is development-only. Before exposing this service publicly, add proper user authentication, secure sessions, CSRF protection, rate limiting, audit logs, encrypted Meta tokens, OAuth state validation, webhook replay/idempotency protection, migrations, backups and monitoring.

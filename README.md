# OpsAgent

A multi-tenant support-operations panel with an AI agent that **proposes, but never applies, changes without a human's approval**.

The sample data is synthetic. It covers two fictional companies:

- **Defterix**: cloud bookkeeping for small businesses.
- **Rezervix**: appointment software for salons and clinics.

Support staff search tickets and read help articles. They can also ask the agent to work on a ticket. The agent can read data and save reply drafts. Anything that changes a record, such as a ticket status or a customer's plan, becomes a pending action. Only an approver can execute it.

> Status: work in progress, built as a portfolio project. The UI and sample data are in Turkish.

## What works today

- **Agent loop with an approval gate.** The model calls tools. Read tools run immediately. Write tools only create a pending action, and the record changes only after a human approves it. Each run is logged step by step, with tokens, cost and latency.
- **Model providers behind one adapter.**
  - `mock`: scripted, no network. Used in tests and load tests.
  - Gemini.
  - Local Ollama (`qwen3:8b`).
  - A fallback chain, for example `gemini,ollama`. The step records which model answered it.
- **RAG over help articles.** Hybrid search (pgvector plus Postgres `turkish` full-text, fused with RRF). An optional LLM reranker. Answers cite their sources, and the agent says "not found" when the articles don't cover the question. Search quality is measured: hit@5 0.93, MRR 0.86 on the labelled set.
- **Prompt-injection defences.**
  - Untrusted text is marked with a per-run nonce ("spotlighting").
  - A cheap pre-classifier flags suspicious tickets.
  - A check rejects drafts that claim an action was taken when it wasn't.
  - All of these are measured with an attack-success-rate eval.
- **PII masking.** Turkish ID numbers, phone numbers, emails, IBANs, tax numbers (VKN) and person names are masked before any text reaches the model, then unmasked in tool arguments.
- **Multi-tenancy.** One schema with `tenant_id` and two layers: an ORM filter plus Postgres row-level security. The app connects with a role that cannot bypass RLS. A leak matrix tests every API route, agent tool, MCP tool and panel page.
- **Authentication and security.**
  - Passwordless email-code login with DB-backed sessions.
  - Roles: viewer < agent < approver < owner.
  - Per-tenant API keys.
  - CSRF tokens on every panel form.
  - Strict CSP and security headers.
  - Rate limits on login and agent runs.
  - A route-by-route auth matrix test.
- **Background jobs.** A Postgres job queue (`SKIP LOCKED`) with a separate worker process. Agent runs and indexing happen outside the request.
- **MCP server.** A read-only MCP server exposes the read tools, with PII masked.
- **Load test.** A traffic generator, `EXPLAIN` helpers and a latency report.

Planned work includes an agent eval set, multi-agent review, an audit log, a React panel, CI and deployment.

## Stack

Python 3.13, FastAPI, SQLAlchemy 2, Alembic, Postgres 17 + pgvector (Docker), Jinja + HTMX, Ollama (embeddings: `qwen3-embedding:0.6b`), `google-genai`, the official `mcp` SDK, and pytest.

## Run it locally (Windows, PowerShell)

Prerequisites:

- Python 3.13
- Docker Desktop
- Optional: [Ollama](https://ollama.com). It is needed for real search embeddings and the local model. Tests and the `mock` agent work without it.

```powershell
git clone https://github.com/DenizErenArici/opsAgent.git
cd opsAgent
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.lock.txt
pip install -e . --no-deps
```

**1. Configuration.** Copy `.env.example` to `.env`, then fill in these values:

| Key | What to put |
|---|---|
| `POSTGRES_PASSWORD` | Any strong password. It must match the password inside `OWNER_DATABASE_URL`. |
| `APP_DB_PASSWORD` | A second password, for the app role. It must match the one inside `DATABASE_URL`. |
| `SECRET_KEY` | Output of `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `AGENT_MODEL` | Optional. `mock` (default), `gemini` (needs `GEMINI_API_KEY`), `ollama`, or `gemini,ollama`. |

Keep `MAILER=console`. Login codes are then printed to the server console and no email is sent.

**2. Database.** Start Postgres, create the schema, and load the sample data:

```powershell
docker compose up -d
python -m alembic upgrade head   # runs as the owner role; also creates the app role
python -m seed                   # two tenants, users, articles, search index
```

The search index needs Ollama with `ollama pull qwen3-embedding:0.6b`. For the local agent model, also run `ollama pull qwen3:8b`.

**3. Start the app.** Use two terminals, both with the venv activated:

```powershell
# terminal 1: web panel + API
python -m uvicorn app.main:app --port 8010 --reload

# terminal 2: background worker (agent runs and indexing wait in the queue without it)
python -m app.worker --concurrency 4
```

**4. Log in.**

1. Open http://127.0.0.1:8010/login.
2. Enter one of the sample users.
3. Copy the 6-digit code from terminal 1.

| User | Tenant | Role |
|---|---|---|
| `sahip@example.com` | Defterix | owner |
| `onay@example.com` | Defterix | approver |
| `temsilci@example.com` | Defterix | agent |
| `izleyici@example.com` | Defterix | viewer |
| `danisman@example.com` | Defterix + Rezervix | agent / viewer (picks a company after login) |
| `sahip.rezervix@example.com` | Rezervix | owner |

To try the agent:

1. Open **Ajan**.
2. Enter a task, for example `Talep 12 durumunu çözüldü yap` ("set ticket 12 to resolved").
3. Approve the proposal as `onay@` or `sahip@`.

**5. API (optional).** The API uses keys, not cookies. Swagger is at http://127.0.0.1:8010/docs.

```powershell
python -m app.admin api-key create --tenant defterix --name local --role VIEWER
# the key is printed once; then:
curl.exe -H "Authorization: Bearer oa_..." http://127.0.0.1:8010/api/v1/plans
```

User and key management:

- `python -m app.admin user add`
- `python -m app.admin user remove`
- `python -m app.admin api-key list`
- `python -m app.admin api-key revoke`

## Tests

```powershell
python -m pytest
```

Database tests run inside a transaction that is rolled back, so they don't change your data. They need the Docker database to be running; without it they are skipped. Tests always use the `mock` model and a fake embedder, so they need no network access and no Ollama.

## Other commands

| Command | Purpose |
|---|---|
| `python -m seed --profile large` | Larger dataset for load tests |
| `python -m loadtest --base-url http://127.0.0.1:8010 --api-key oa_...` | Load test (set `AGENT_RUNS_PER_HOUR` high on the server) |
| `python -m eval.search_eval --check` | Search-quality eval against the stored baseline |
| `python -m app.mcp_server` | Read-only MCP server for one tenant (`MCP_TENANT`) |

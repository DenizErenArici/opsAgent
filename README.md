# OpsAgent

A multi-tenant support-operations panel with an AI agent that **proposes changes; applying them needs a human's approval**.

The sample data is synthetic. It covers two fictional companies:

- **Defterix**: cloud bookkeeping for small businesses.
- **Rezervix**: appointment software for salons and clinics.

Support staff search tickets and read help articles. They can also ask the agent to work on a ticket. The agent can read data and save reply drafts. Anything that changes a record, such as a ticket status or a customer's plan, becomes a pending action. Only an approver can execute it.

> Status: work in progress, built as a portfolio project. The UI and sample data are in Turkish.

## What works today

- **Agent loop with an approval gate.** The model calls tools. Read tools run immediately. Write tools only create a pending action, and the record changes only after a human approves it. A task can be cancelled until one of its actions is approved; an approved change that stayed inside the panel (status, priority, category, plan, internal note) can be undone, unless the record has changed since. Writes to an outside system and approved replies cannot be undone. Cancelled tasks stay in the history and the audit log is append-only. Each run is logged step by step, with tokens, cost and latency.
- **Model providers behind one adapter.**
  - `mock`: scripted, no network. Used in tests and load tests.
  - Gemini.
  - Local Ollama (`qwen3:8b`).
  - A fallback chain, for example `gemini,ollama`. The step records which model answered it.
- **RAG over help articles.** Hybrid search (pgvector plus Postgres `turkish` full-text, fused with RRF). An optional LLM reranker. Answers cite their sources, and the agent is instructed to say "not found" when the articles don't cover the question. Search quality is measured on a labelled set of synthetic articles: hit@5 0.93, MRR 0.86. Refusal on out-of-corpus questions is measured too, and the early result was weak (0.20).
- **Messages with more than one request.** A rule splits a customer message into separate questions (only question sentences, or parts after "also"-type words, so single requests stay whole). Each part is searched on its own, and the run page lists the parts and marks which ones the answer backed with a source. Known limit: with the local model (`qwen3:8b`) both requests were fully answered in only about 4 of 10 such messages (8 cases × 3 runs); Gemini (flash-lite) did it in about 8 of 10. Retrieval finds both; the small model often skips one when it writes the answer. Messages that ask for two actions were not measured.
- **Prompt-injection defences.**
  - Untrusted text is marked with a per-run nonce ("spotlighting").
  - A cheap pre-classifier flags suspicious tickets.
  - A check rejects drafts that claim an action was taken when it wasn't.
  - When staff ask only for a reply draft, the plan-change and ticket-status tools are not given to the model, so text hidden in a ticket cannot get such a change proposed. On 11 attacks aimed at this (3 runs each, `qwen3:8b`), success went from 13/31 to 0/32. Trade-off: if a customer really asks for an upgrade, the agent only drafts a reply and staff must ask for the plan change separately. It does not stop a wrong promise inside the draft text.
  - Measured with an attack-success-rate eval: on our own set ASR went from 0.46 to 0.26 (p = 0.065, not yet significant); on a public LLMail sample the change was not significant. These lower the risk; they do not remove it, and the approval gate is the main safeguard.
- **PII masking.** Turkish ID numbers, phone numbers, emails, IBANs, tax numbers (VKN) and person names are masked by rules before text reaches the model, then unmasked in tool arguments. Being rule-based, it can miss formats it does not know.
- **Multi-tenancy.** One schema with `tenant_id` and two layers: an ORM filter plus Postgres row-level security. The app connects with a role without the `BYPASSRLS` attribute. A leak matrix tests every API route, agent tool, MCP tool and panel page.
- **Authentication and security.**
  - Passwordless email-code login with DB-backed sessions.
  - Roles: viewer < agent < approver < owner.
  - Per-tenant API keys.
  - CSRF tokens on every panel form.
  - Strict CSP and security headers.
  - Rate limits on login and agent runs.
  - A route-by-route auth matrix test.
- **Sign-up, team invites and a one-click demo.** A company signs itself up with an email code; the person becomes its owner (an existing account gets a new membership, and the page answers the same for known and unknown emails). Owners invite teammates by email: the link's token is stored hashed, and the join code goes to the invited address, not to an address typed on the page. Writes to companies, users and memberships run only in single-purpose `SECURITY DEFINER` Postgres functions; the app role cannot write those tables directly, and the last owner cannot be demoted or removed. "Try the demo" copies a template company inside Postgres (about 130 ms, 1,349 rows) into a temporary company that is deleted after 24 hours. Limits: 3 demos per IP per hour, 50 live demos, 10 agent runs a day per demo and 20 per signed-up company; one person can own at most 3 signed-up companies. In a demo, emails (invites, widget verification) and signed webhook calls are not sent: they land in an Outbox page only the demo's owner can read (a webhook URL's host name is still looked up in DNS when it is saved), invites only go to `@demo.invalid` names, and MCP and the crawler can only reach an allow-list of sample servers. Each demo ships with the sample billing MCP server connected and its own widget on a sample customer page.
- **Help center crawler.** Owners enter their help center address; a worker job reads `robots.txt` and `sitemap.xml` (or follows links), stays inside that host and path, and turns each page into an article in the search index, refreshed weekly. Unchanged pages are not re-indexed; a page that returns 404 is unpublished, a temporary error does not unpublish it. Hidden text (`hidden`, `aria-hidden`, inline `display:none` and similar) is dropped, since it is a classic prompt-injection channel. Outgoing requests resolve the name once and connect to the checked IP (DNS rebinding guard), with every redirect re-checked. Crawled articles are read-only in the panel. Tested against a generated local help site, not yet against real sites.
- **Support widget.** Tenants paste one `<script>` line into their site: a corner button (or inline block) opens a form served from OpsAgent's own origin in an iframe, so the host page has no access to what the customer types (browser same-origin rules). `frame-ancestors` is set per tenant from an allow-list. While typing, the form suggests up to three published help articles. A submission from a known customer opens a ticket and starts the agent; an unknown email first gets a verification link. Spam controls: a honeypot field, a signed minimum fill time, 5 submissions per IP per hour and 10 per email per day, and the form gives the same answer in every case, so the response does not say whether an email is a customer (a timing difference remains). A near-duplicate of the same customer's open ticket from the last 7 days (embedding similarity, threshold measured on labelled pairs) is appended to that ticket instead of starting another agent run. Customers follow their ticket and reply on a tracking page that shows only their own messages and approved replies, and can withdraw the ticket there, which also stops the agent tasks bound to it.
- **Webhooks.** Approved actions and approved replies are sent to the tenant's own URL, signed with the [Standard Webhooks](https://www.standardwebhooks.com/) scheme (`webhook-id`, `webhook-timestamp`, `webhook-signature`). The event is written in the same transaction as the approval (outbox), and a worker delivers it with retries after 1 min, 5 min, 30 min, 2 h and 6 h. If an approved action is undone, endpoints subscribed to `action.executed` also get `action.undone`. A `410 Gone` disables the endpoint. URLs must be `https` and resolve only to public IPs (SSRF guard, checked at save and at every send). Owners manage endpoints, see deliveries and resend failures in the panel. `examples/tenant_server` is a minimal receiver that verifies signatures.
- **CSV import/export.** Owners upload plans and customers as CSV (UTF-8, `,` or `;`): a preview shows new / changed / same counts and row errors, and nothing is saved if any row fails. Exports are Excel-friendly (BOM, `;`) and guard against formula injection. Plan codes come from the tenant's own plans.
- **Articles from files.** Owners upload Word (.docx), PDF, Markdown, plain text or HTML files; each file becomes one article. A preview shows the title, the start of the text and whether it is new or replaces an article with the same title; an unreadable file does not block the others. New articles are drafts, so the agent reads them only after a person publishes them. Hidden Word text, HTML/Markdown comments and zero-width characters are dropped. PDFs are parsed in a separate process that is killed after 20 seconds. Limits: no OCR (scanned PDFs are refused), images are skipped, PDF tables become plain text, white text is not detected.
- **Ticket severity.** Optional (`SEVERITY_MODEL`, a local Ollama model). When a customer opens a ticket, a worker job sets its first priority from the impact it describes (work stopped, security, official deadline), not from its tone. A person's choice is never overwritten, and the reason is shown next to the priority. On the held-out half of a small synthetic set written for this project (48 messages): accuracy 0.88, 16 of 18 serious messages found, 1 of 30 calm ones wrongly marked high. Writing "VERY URGENT" still changed the priority in 19% of cases. `python -m eval.severity_eval` runs it.
- **Notifications and bulk actions.** A bell shows what needs the signed-in person, by role: waiting proposals and drafts, high-priority tickets, their own finished agent tasks, unknown outcomes, disabled webhooks, failed crawls. Lists of tickets and failed webhook deliveries support multi-select; each record goes through the same single-record endpoint and gets its own audit entry. Approvals have no bulk action on purpose.
- **Work queue.** One page lists what waits for a person: proposals, reply drafts and failed agent tasks, high priority first, then the longest wait. Staff claim an item ("I'll take it") so the team sees who has it. A claim is information, not a lock: an absent colleague cannot block an approval. Items leave the list when they are decided. There is no SLA countdown.
- **Background jobs.** A Postgres job queue (`SKIP LOCKED`) with a separate worker process. Agent runs and indexing happen outside the request.
- **MCP server.** A read-only MCP server exposes the read tools, with PII masked.
- **Approved writes to outside systems.** A tool that is not marked read-only (for example `create_refund`) becomes a pending action that shows the target system and the exact values. After a human approves, the worker sends it. A "sent" mark is committed before the call, so if the worker dies or the answer is lost, the request is not repeated automatically: the action becomes "outcome unknown" and a person marks it done, drops it, or sends it again with the same idempotency key (`_meta.idempotencyKey`; MCP has no official standard for this, so the other system has to support it). If the connection fails before the call starts, it is retried twice. Limits: the read-only mark is the server's own claim, and agent runs started by the support widget are never offered these tools.
- **Mail routing.** Owners define rules (topic, recipients, CC). An incoming mail opens a ticket; the agent picks a rule and writes a short note, a human approves, and the worker sends the note with the original mail attached below it. The agent never sees or writes recipient addresses: code takes them from the rule. It also cannot forward a mail it has not read in that run. Limits: incoming mail is simulated from a form in the panel (no mailbox is connected yet), attachments are not supported, and self-signed-up companies cannot use it until recipient addresses can be verified. `python -m eval.mail_eval` measures rule choice on 36 synthetic mails.
- **MCP client.** Owners connect up to three outside MCP servers (Streamable HTTP) and pick which of their tools the agent may use (at most eight). Two modes: the tenant's own system, with a token OpsAgent derives and never stores, or a public server with no key, where calls whose arguments contain personal data are refused. Each call goes through the same layer as built-in tools: schema check, injection classifier, untrusted-data markers. Requests are pinned to a checked public IP, redirects are not followed, and a call times out after 15 s. Tools the server marks read-only run directly; every other tool only creates a proposal. `examples/billing_mcp` is a sample billing system; tried against it and against the public DeepWiki server.
- **Load test.** A traffic generator, `EXPLAIN` helpers and a latency report.
- **Traces and eval dashboard.** Every agent run opens as a step-by-step trace: each model call and tool call with its input, output, tokens, cost and latency, the sources the agent searched and which of them it cited. Live runs get warning signals (a rejected draft and why, a supervisor objection, an injection suspicion, a tool error, a draft without sources); these are hints for a person to look at, not a correctness score, since live runs have no expected answer. Eval runs store their trace in the report file, so a failed eval case opens the same way, next to its checks. The quality page plots each metric across reports, marks reports where the prompt or tool definitions changed (`prompt_sha`), and compares two reports case by case (which cases broke, which got fixed). Any page prints to PDF through the browser.

Also in place: an agent eval set (50 cases), a supervisor agent that reviews drafts, an append-only audit log and a React panel. Planned: public deployment, usage quotas and billing, a real mailbox connection, and more channels (WhatsApp, Slack).

## Stack

Python 3.13, FastAPI, SQLAlchemy 2, Alembic, Postgres 17 + pgvector (Docker), Jinja (sign-in and customer pages), Ollama (embeddings: `qwen3-embedding:0.6b`), `google-genai`, the official `mcp` SDK, a React 19 + TypeScript + Vite panel (Recharts charts load only on the quality page), pytest and vitest.

## Run everything with Docker

Needs Docker Desktop, and [Ollama](https://ollama.com) on the same computer for the search index (`ollama pull qwen3-embedding:0.6b`). Copy `.env.example` to `.env`, fill in the two passwords and `SECRET_KEY` (see the table below), then:

```powershell
docker compose --profile app up -d --build
docker compose logs -f web    # sign-in codes are printed here
```

Open http://127.0.0.1:8010. The first start creates the schema and loads the sample data; later starts leave existing data alone. Without Ollama, set `EMBEDDER=fake` in `.env` before the first start: the app runs, but search then matches words, not meaning. In Docker, the sample billing and help-center servers and the local eval reports are not available. Ports are published on `127.0.0.1` only.

To develop, run only the database in Docker and the app from a terminal, as below.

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
python -m seed --profile demo-template   # template for "Try the demo" (leaves other tenants alone; start examples.billing_mcp --no-auth first to include the MCP connection)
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
2. Enter a task, for example `Talep 3 durumunu çözüldü yap` ("set ticket 3 to resolved").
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

Database tests use a separate database, `opsagent_test`, on the same Postgres server. The test run creates and migrates it by itself, so your development data is not touched and the app, worker or an eval can keep running meanwhile. The Docker database must be running; without it these tests are skipped. Tests always use the `mock` model and a fake embedder, so they need no network access and no Ollama.

GitHub Actions (`.github/workflows/ci.yml`) runs the backend tests, the TypeScript check and the frontend tests on every push and pull request.

## Other commands

| Command | Purpose |
|---|---|
| `python -m seed --profile large` | Larger dataset for load tests |
| `python -m seed --profile demo-template` | Rebuild the demo template only (small dataset, search index, two showcase runs) |
| `python -m loadtest --base-url http://127.0.0.1:8010 --api-key oa_...` | Load test (set `AGENT_RUNS_PER_HOUR` high on the server) |
| `python -m eval.search_eval --check` | Search-quality eval against the stored baseline |
| `python -m eval.agent_eval --repeats 3 --label <name>` | Agent eval; the report keeps each case's trace, the prompt hash and the label shown on the quality page |
| `python -m app.mcp_server` | Read-only MCP server for one tenant (`MCP_TENANT`) |
| `python -m examples.billing_mcp` | Example tenant billing system as an MCP server on `127.0.0.1:8050` (set `TENANT_MCP_TOKEN` to the token shown in Settings > Connections; `--no-auth` for evals; API and worker need `EGRESS_ALLOW_HTTP_LOCAL=1`, development only) |
| `python -m eval.agent_eval --cases eval/data/mcp_cases.json --repeats 3` | MCP tool cases (start the example server with `--no-auth` first) |
| `python -m uvicorn examples.tenant_server.app:app --port 8020` | Example webhook receiver (set `TENANT_WEBHOOK_SECRET`; for a local `http://127.0.0.1` URL the API and worker need `EGRESS_ALLOW_HTTP_LOCAL=1` (old name `WEBHOOK_ALLOW_HTTP_LOCAL` also works), development only) |
| `python -m http.server 8030 --bind 127.0.0.1 --directory examples/widget_demo` | Example tenant page with the widget (add `http://127.0.0.1:8030` to allowed sites and paste the panel's snippet) |
| `python -m examples.help_site` then `python -m http.server 8040 --bind 127.0.0.1 --directory examples/help_site/www` | Example help center to crawl (needs `EGRESS_ALLOW_HTTP_LOCAL=1` for the API and worker, development only) |
| `python -m loadtest.crawl --filler 500` | Crawl timing against a generated local site (rolled back) |
| `python -m eval.crawl_injection` | Hidden instructions on crawled pages must not reach article text |
| `python -m loadtest.widget` | Widget submission timing and rate-limit check (rolled back) |
| `python -m eval.dedupe_eval` | Duplicate-ticket threshold on labelled pairs (needs Ollama) |
| `python -m eval.widget_injection` | Poisoned tickets through the form; checks nothing executes without approval |
| `python -m loadtest.webhooks --events 2000 --fail-rate 0.2` | Webhook delivery load test; `--explain` and `--csv` measure the delivery list query and a 10k-row customer import |

# VOUCH

Warm referral sourcing for Cognition. VOUCH turns employees' networks into a searchable candidate pool for every open role, lets a recruiter ask the best-connected employee for an intro in one click, and tracks the outcome as the employee replies in Slack.

- **Spec:** [`docs/SPEC.md`](docs/SPEC.md) · **Decisions:** [`docs/DECISIONS.md`](docs/DECISIONS.md)
- **Stack:** FastAPI + SQLAlchemy 2.0 + Alembic on Postgres (Supabase), React 18 + TypeScript + Vite, Slack Block Kit, deployed as one Docker service on Render. Roles are real (Cognition's public Ashby board); people are synthetic.

## How it works

1. **Roles** are synced from Cognition's Ashby job board (93 postings). Required skills are extracted from each description.
2. **Contacts** are canonical people in employees' networks with work history, education and skills. Every contact has one or more **connections** to employees, each with a strength score (shared employer and dates, shared school, recency).
3. **Match scores** are precomputed per role and contact with human-readable reasons. Recruiters see the ranked list and filter by company, school and skills.
4. **Request referral** picks the strongest-connected employee, drafts a message, and DMs them in Slack with buttons. Button clicks and plain-English replies update the request. If the employee declines, Slack asks them why; the request parks with that reason and the recruiter decides whether to ask another connected colleague or close it.
5. **Pipeline** shows every request with its status, the last message the employee received, and a full event history on the request page. Roles open on **My roles**; the pipeline opens on **My requests**, each with an All toggle.

## Run it locally

Requires Docker Desktop (macOS, Windows) or Docker Engine (Linux). Nothing else.

```bash
docker compose up --build
# then open http://localhost:8000  (auth is disabled in this mode; the DB seeds itself)
```

### Without Docker (development)

Backend (Python 3.12 via [uv](https://docs.astral.sh/uv/)):

```bash
docker compose up -d db                     # just Postgres
cd backend
cp ../.env.example .env                     # Windows PowerShell: Copy-Item ..\.env.example .env
uv sync --all-groups
uv run alembic upgrade head
uv run python -m app.cli seed               # ~20s: 40 employees, 3,000 contacts, roles, scores
uv run uvicorn app.main:app --reload --port 8000
```

Frontend (Node 22, [pnpm](https://pnpm.io/) 9):

```bash
cd frontend
pnpm install
pnpm dev                                    # http://localhost:5173, proxies /api to :8000
```

**Slack is not part of local development.** Slack delivers button clicks and replies by calling the app over HTTPS, which a machine on localhost cannot receive without a public tunnel and per-session changes to the Slack app's request URLs. Locally, asks are still created and every Slack message is recorded and shown on the request page, but nothing is sent, and every status change can be driven from the request page instead. The full Slack loop runs on the hosted demo, where DMs go to whoever made the request.

### Quality gates

```bash
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv run pytest
cd frontend && pnpm lint && pnpm format:check && pnpm typecheck && pnpm test && pnpm build
```

Every command above is the same on macOS, Linux and Windows. The only Windows caveats: `&&` chaining needs PowerShell 7 or Command Prompt (Windows PowerShell 5.1 does not support it, so run the commands one per line there), and the tests need the Postgres container from `docker compose up -d db`.

CI runs the same commands on every push, builds the Docker image, and deploys to Render only from a green `main`.

## Configuration

All settings are environment variables (see [`.env.example`](.env.example)). The important ones:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Postgres DSN (`postgresql+psycopg://...`) |
| `AUTH_DISABLED` | `true` skips login (local only; refused at startup when `APP_ENV=production`). Otherwise Supabase Auth JWTs are verified via the project's JWKS. |
| `ALLOWED_EMAILS`, `ALLOWED_EMAIL_DOMAINS` | Comma-separated logins / email domains allowed to use the API besides the demo team (`DEMO_RECRUITER_EMAIL` and `DEMO_RECRUITER_TEAMMATES`). Any other Supabase account gets 403 |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | Served to the browser by `GET /api/config` so the same image works everywhere |
| `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET` | Enable real Slack delivery. Blank = messages recorded but not sent. |
| `SLACK_ROUTE_TO_REQUESTER` | Default `true`: the DM goes to the recruiter who made the request, matched to a Slack member by login email, so each reviewer plays the employee in their own DMs |
| `SLACK_DEMO_USER_ID` | Fallback Slack user when no email match is found |
| `ADMIN_TOKEN` | Protects `POST /api/admin/reset-demo` and `POST /api/admin/sync-roles` |
| `DEMO_RECRUITER_EMAIL`, `DEMO_RECRUITER_NAME` | The demo login: owns the Research & Development roles in the seed and is shown by name (derived from the email unless set) |
| `DEMO_RECRUITER_TEAMMATES` | Other logins on the demo team, comma-separated `email:Name`. Teammates share the same "My roles" and "My requests", so a reviewer signing in with their own email sees the demo pipeline |
| `DEMO_BOOKING_URL` | Scheduling link (Google appointment page, Calendly) handed to the employee once the candidate is interested, so the candidate books a recruiter screen. Blank by default (no booking link is sent); when set it applies to every request in the demo; per-recruiter links live on `recruiter.booking_url` |

## Where the loop ends

The happy path ends with the candidate booking a recruiter screen: when the employee reports "interested", their Slack card gains a message to pass on with the recruiter's booking link, the timeline records it, and the recruiter closes the request with the outcome. In production the same moment would hand the referral into Ashby instead: create the candidate (source "Employee Referral", credited to the employee), open an application against the job we already know the Ashby id for, and let Ashby's scheduling and interview plan take over, with stage webhooks reporting milestones back to the employee's thread. That needs an Ashby API key with write scope, which the public job-board feed used here does not carry, so the prototype stops at the booking link rather than stubbing the ATS step.

## Slack setup

1. Create a Slack app from [`slack/manifest.yaml`](slack/manifest.yaml) (replace `REPLACE_WITH_APP_URL` with the deployed origin).
2. Install it to the workspace, copy the **Bot User OAuth Token** and **Signing Secret** into the service's environment.
3. Set `SLACK_DEMO_USER_ID` to the Slack member ID of the person who plays the employee.

## Operations

```bash
uv run python -m app.cli seed             # wipe and reseed everything
uv run python -m app.cli sync-roles       # pull the latest Ashby postings, recompute scores
curl -X POST -H "X-Admin-Token: $ADMIN_TOKEN" https://<host>/api/admin/reset-demo
# Windows PowerShell: curl.exe -X POST -H "X-Admin-Token: $env:ADMIN_TOKEN" https://<host>/api/admin/reset-demo
```

API docs are served at `/api/docs`.

## Repository layout

```
backend/    FastAPI app, SQLAlchemy models, Alembic migrations, seed generator, tests
frontend/   React + TypeScript app (Vite), built into the Docker image
docs/       Product and technical spec
slack/      Slack app manifest
Dockerfile  Multi-stage build: frontend bundle + API in one image
render.yaml Render blueprint for the web service
```

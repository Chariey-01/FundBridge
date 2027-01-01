# FundBridge

FundBridge is an impact crowdfunding platform for East Africa. Donors give through PayPal. Beneficiaries are onboarded by community agents, verified by reviewers, and request payouts against a ledger. SMS and USSD let a beneficiary follow a campaign on a basic phone. A React web app covers the same journeys in a browser.

This repository contains the Flask API, the typed TypeScript client, and the React frontend. PayPal, SMS, USSD, and AI all have local or sandbox paths. None of those providers has been exercised against a live production account from this tree.

## What is implemented

- Donor registration and sign-in with JWT access tokens (15 minutes, no refresh endpoint).
- Role assignment by an admin, first-admin bootstrap CLI, and role checks on the API.
- Agent onboarding and reviewer verification of beneficiaries.
- Campaign drafts, submission, review, publication, keyword search, and ledger-backed raised totals.
- Organization records, membership, and organization-owned campaigns.
- PayPal Orders v2 donation orders, server-side capture, signed webhooks, refund/reversal ledger debits, and reconciliation.
- Payout requests, reservation, and reviewer approval. The only payout provider is a labelled simulator. Approval is not a receipt.
- AI draft, translation, search, assistant, and status explanation behind a provider abstraction, with deterministic fallbacks when no OpenAI key is set.
- SMS/USSD menus, PIN checks, and a labelled simulator. Africa's Talking adapters exist and have been tested against a local double, not the live network.
- React 18 + Vite frontend for visitors, donors, creators, beneficiaries, agents, reviewers, admins, and organizations.

## What is not live

| Integration | Current state |
|---|---|
| PayPal | Sandbox adapter. Completes a donation only after a verified capture, webhook, or reconcile. No live PayPal payment has been made from this repository. |
| Mobile-money payouts | Simulator only. Approved payouts stop at `approved_for_submission`. |
| SMS / USSD | Simulator by default. Africa's Talking code is present and unproven on a real shortcode. |
| OpenAI | Optional. Without a key the API uses deterministic fallbacks. |

A donation is successful only when the server records `completed`. A payout is paid only when the server records `succeeded`. The simulator never reports `succeeded`.

## Architecture

```
frontend/          React 18 + Vite + TypeScript SPA
contracts/         Typed fetch client shared by the SPA and backend live tests
backend/           Flask + SQLAlchemy + Alembic API
docs/              Deployment, provider, and integration notes
```

The browser talks to `/api/v1` on the Flask origin. In local development, Vite proxies `/api` to `FUNDBRIDGE_BACKEND_URL`. Money is stored as `Numeric`/`Decimal` and returned as decimal strings. Campaign balances come from immutable ledger entries.

PostgreSQL is required for production and for concurrency tests. SQLite works for a local trial and for most unit tests.

## Stack

- Backend: Python 3.12, Flask, Flask-SQLAlchemy, Flask-Migrate/Alembic, Flask-JWT-Extended, Flask-Cors, gunicorn
- Database: PostgreSQL (psycopg 3). SQLite for local unit tests.
- Frontend: React 18, Vite 6, TypeScript, React Router
- Contracts: TypeScript client in `contracts/fundbridge-client.ts`
- Tests: pytest, Vitest, Playwright

## Setup

### Backend

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-deploy.txt
cp .env.example .env
# set SECRET_KEY, JWT_SECRET_KEY, DATABASE_URL, FRONTEND_ORIGIN
set -a; . ./.env; set +a
.venv/bin/flask --app run:app db upgrade
.venv/bin/flask --app run:app fundbridge-admin create-admin --email you@example.org
.venv/bin/flask --app run:app run --port 5000
```

Public registration always creates a `donor`. The first admin is created with the CLI. That admin assigns other roles through `PUT /api/v1/admin/users/{id}/role`.

Optional demo data: `flask --app run:app fundbridge-demo seed`. It refuses `FLASK_ENV=production`.

### Frontend

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

The dev server listens on `http://localhost:5173` and proxies `/api` to `http://127.0.0.1:5000`.

### Contracts

```bash
cd contracts
npm ci
npm test
```

## Environment variables

Placeholders live in [`backend/.env.example`](backend/.env.example) and [`frontend/.env.example`](frontend/.env.example). Copy those files; do not commit real values.

| Variable | Required | Purpose |
|---|---|---|
| `FLASK_ENV` / `FUNDBRIDGE_ENV` | production | `production` refuses SQLite, short secrets, and a missing frontend origin |
| `SECRET_KEY`, `JWT_SECRET_KEY` | yes in production | Flask and JWT secrets, at least 32 characters |
| `DATABASE_URL` | yes in production | `postgresql+psycopg://user:pass@host:5432/fundbridge` |
| `FRONTEND_ORIGIN` or `FRONTEND_ORIGINS` | yes in production | CORS allowlist |
| `PAYPAL_CLIENT_ID`, `PAYPAL_CLIENT_SECRET`, `PAYPAL_WEBHOOK_ID`, `PAYPAL_BASE_URL` | for donations | Without a client ID, order creation returns `PAYMENT_PROVIDER_UNCONFIGURED` |
| `PAYOUT_PROVIDER` | no | `simulator` is the only implemented provider |
| `AI_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_MODEL` | no | Fallbacks run when no key is set |
| `SMS_PROVIDER`, `AT_USERNAME`, `AT_API_KEY`, `MESSAGING_CALLBACK_TOKEN` | for SMS/USSD | Callbacks fail closed when the token is empty |
| `VITE_API_BASE_URL` | production frontend | Flask origin, no trailing slash. Empty means same origin |
| `FUNDBRIDGE_BACKEND_URL` | local frontend | Vite proxy target |

Generate secrets with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.

## Tests

```bash
# Backend unit, integration, migration, and live gunicorn journeys
cd backend
.venv/bin/pytest tests -q

# PostgreSQL concurrency and migration parity
POSTGRES_TEST_DATABASE_URL=postgresql+psycopg://fundbridge:fundbridge@localhost:5432/fundbridge_test \
E2E_DATABASE_URL=postgresql+psycopg://fundbridge:fundbridge@localhost:5432/fundbridge_e2e \
.venv/bin/pytest tests -q

# Frontend
cd frontend
npm run typecheck
npm run lint
npm test
npm run build

# Browser journeys against the real API and a production frontend build
# PayPal is the local test double, not PayPal.
E2E_PYTHON=/path/to/backend/.venv/bin/python \
E2E_DATABASE_URL=postgresql+psycopg://fundbridge:fundbridge@localhost:5432/fundbridge_web_e2e \
npm run e2e
```

GitHub Actions workflows are in `.github/workflows/`. A failed run with no runner assigned is an Actions infrastructure problem, not a test result.

## API

Base path: `/api/v1`. Success: `{ "data": ..., "meta": {} }`. Failure: `{ "error": { "code", "message", "details" } }`.

| Method | Path | Auth |
|---|---|---|
| GET | `/health` | public |
| GET | `/public/config` | public |
| POST | `/auth/register` | public |
| POST | `/auth/login` | public |
| GET | `/auth/me` | user |
| GET | `/campaigns`, `/campaigns/{id}` | public for published campaigns |
| POST | `/campaigns` | creator, admin |
| PATCH | `/campaigns/{id}` | campaign creator, draft only |
| POST | `/campaigns/{id}/submit` | campaign creator |
| POST | `/campaigns/{id}/review` | reviewer, admin |
| GET | `/campaigns/review-queue` | reviewer, admin |
| GET | `/me/campaigns` | user |
| GET | `/campaigns/{id}/funds` | public summary; staff see the full balance |
| POST | `/beneficiaries` | agent, admin |
| GET/PATCH | `/beneficiaries/me` | beneficiary |
| GET | `/beneficiaries/me/campaigns` | beneficiary |
| GET | `/beneficiaries`, `/beneficiaries/{id}` | reviewer, admin |
| GET | `/beneficiaries/lookup` | creator, admin |
| POST | `/beneficiaries/{id}/verification` | reviewer, admin |
| POST | `/donations/orders` | signed-in donor |
| POST | `/donations/{id}/capture`, `/donations/{id}/reconcile` | donor or staff |
| GET | `/donations/{id}`, `/me/donations` | donor or staff |
| POST | `/webhooks/paypal` | PayPal signature |
| POST | `/payouts` | beneficiary, admin |
| GET | `/payouts`, `/payouts/{id}` | owner or staff |
| POST | `/payouts/{id}/review` | reviewer, admin |
| POST/GET | `/organizations`, `/organizations/me`, `/organizations/{id}` | mixed |
| GET/POST | `/organizations/{id}/members` | members / org admins |
| POST | `/organizations/{id}/verification` | reviewer, admin |
| GET | `/organizations/{id}/campaigns` | public for verified orgs |
| GET | `/admin/users` | admin |
| PUT | `/admin/users/{id}/role` | admin |
| POST | `/ai/campaign-draft`, `/ai/translate`, `/ai/beneficiary-assistant`, `/ai/campaign-search`, `/ai/status-explanation` | mixed |
| GET | `/ai/status`, `/integrations/status`, `/messaging/status` | public |
| POST | `/messaging/ussd`, `/messaging/sms/inbound`, `/messaging/sms/delivery` | callback token |
| GET/POST | `/messaging/simulator*` | demo flag |

More detail: [`backend/API_CONTRACT.md`](backend/API_CONTRACT.md), [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md), [`docs/integration/operations-and-frontend.md`](docs/integration/operations-and-frontend.md).

## Security notes

- Passwords and USSD PINs are hashed with Werkzeug (`generate_password_hash`).
- JWTs are bearer tokens. The SPA stores the access token in `sessionStorage`.
- Login, registration, donation orders, and organization writes are rate-limited in process.
- CORS allows only the configured frontend origin. Credentialed cookies are not used.
- Production boot refuses SQLite, missing or short secrets, and a missing frontend origin. `DEBUG` is forced off.
- Donation and payout reads check ownership or staff role.
- Admin routes require the admin role. Public registration cannot assign a role.

Open items are listed in [`docs/RELEASE_AUDIT.md`](docs/RELEASE_AUDIT.md) and [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md). Rate limits are per process. There is no logout or token revocation. Payouts cannot reach a mobile-money account until a licensed provider is added.

## Status

The backend, typed client, and frontend are in this tree and can be run locally. Provider integrations remain sandbox, simulated, or unconfigured until credentials and a payout partner exist. This repository does not deploy itself.

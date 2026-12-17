# Lookout

A self-hosted household finance planner. It forecasts cash flow across your
accounts, plans savings toward goals (a house purchase first, vacations and
big purchases later), and can import bank CSV exports to compare plan and
reality.

> Status: foundation phase. See [docs/design.md](docs/design.md) for the full
> design and roadmap.

## Concepts

- **Real vs. forecast.** Real transactions (what the bank says happened) and
  forecast items (what we expect) live in separate tables. The projection is
  computed from both and never stored as fact.
- **Virtual accounts.** Named pots (for example "House") that earmark part of
  one real account. A real balance is split into pots plus an unallocated
  remainder, so money is never counted twice.
- **Agenda and goals.** Dated entries that can carry a goal, rated by how
  likely the forecast is to meet it.
- **One shared planner.** Several users, one admin; everyone sees the same data.

## Stack

| Part | Technology |
| --- | --- |
| API | Python 3.13, FastAPI, async SQLAlchemy, Alembic |
| Database | PostgreSQL 16 |
| Frontend | Next.js (React, TypeScript) |
| Packaging | Docker images, Docker Compose |
| CI | GitHub Actions, images published to GHCR |

```
browser -> reverse proxy -+-> /api/*  -> backend (FastAPI :8000) -> PostgreSQL
                          +-> /*      -> frontend (Next.js :3000)
```

## Quick start (Docker)

```bash
cp .env.example .env
# edit .env: set POSTGRES_PASSWORD, SECRET_KEY (openssl rand -hex 32),
# BOOTSTRAP_ADMIN_PASSWORD (12+ characters)
docker compose --profile local up --build
```

Open http://localhost:8080. The backend applies database migrations on every
start, so there is no separate migration step.

## Local development

Backend (needs [uv](https://docs.astral.sh/uv/) and a Postgres 16 database):

```bash
cd backend
uv sync
export DATABASE_URL=postgresql+asyncpg://planner:<password>@localhost:5432/planner
export SECRET_KEY=$(openssl rand -hex 32)
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
uv run pytest
```

Frontend:

```bash
cd frontend
npm ci
npm run dev
```

In development Next.js rewrites `/api/*` to `http://localhost:8000` (override with
`BACKEND_URL`). API calls stay relative (`/api/...`) so one image works in every
environment. Commit `package-lock.json`; the Dockerfile and CI use `npm ci`.

## Configuration

Everything comes from environment variables. `.env.example` lists them all.

| Variable | Purpose |
| --- | --- |
| `ENVIRONMENT` | `development`, `test` or `production` |
| `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD` | Database credentials (Compose builds `DATABASE_URL`) |
| `SECRET_KEY` | Session signing key, at least 32 characters |
| `COOKIE_SECURE` | `false` only for plain-http local use |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` | First admin, created when none exists |
| `IMAGE_PREFIX`, `IMAGE_TAG` | Image names used by Compose |

The app refuses to start when a secret is missing or still a `change-me`
placeholder.

## Database migrations

```bash
cd backend
uv run alembic revision --autogenerate -m "describe the change"
uv run alembic upgrade head
```

Review every generated migration before committing it. In containers,
`entrypoint.sh` runs `alembic upgrade head` before the API starts.

## CI/CD

- `.github/workflows/ci.yml` runs on pull requests and on `develop`, `main`
  and `v*` tags: backend checks (ruff, pyright, migrations, pytest against
  Postgres 16), frontend checks (lint, typecheck, tests, build) and a secret scan.
- On pushes, the Docker job publishes `backend` and `frontend` images to GHCR,
  tagged by branch, commit SHA and version tag. Pull requests only build them.
- Deployment lives in a separate private repository that holds the Compose
  file and the real environment values for each environment. It pulls the
  published images and restarts the stack.

## Local checks

Install the hooks once (after `uv sync` in `backend/` and `npm ci` in
`frontend/`):

```bash
pip install pre-commit && pre-commit install
```

On every commit pre-commit runs file hygiene checks (trailing whitespace, YAML/
TOML/JSON validity, merge conflicts, private keys), Ruff lint and format, Pyright,
backend pytest, and frontend ESLint, TypeScript and Vitest. Run everything
(including the Next.js build) manually with:

```bash
./scripts/check.sh
```

CI runs the same checks against Postgres 16, runs a Gitleaks secret scan, and
builds (and on pushes publishes) the Docker images.

## Security and public-repo rules

- No credentials, keys or real data in this repository or its history.
- Real KBC exports and database dumps are git-ignored; test data is synthetic
  and lives in `backend/tests/fixtures/`.
- Report vulnerabilities privately, see [SECURITY.md](SECURITY.md).

## Project layout

```
backend/            FastAPI app, Alembic migrations, tests, Dockerfile
frontend/           Next.js app and Dockerfile
deploy/             Local reverse proxy config
docs/               Design documents
.github/workflows/  CI pipeline
docker-compose.yml  db + backend + frontend (+ local proxy)
```

## License

Not chosen yet. Add a `LICENSE` file before making the repository public.

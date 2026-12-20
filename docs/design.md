# Household Finance Planner – High-Level Design

*Draft v0.1 · self-hosted web app for forecasting and planning household finances*

## 1. Purpose and goals

A small, self-hosted web app for a household sharing one planner, to **forecast cash flow** across their accounts, plan the savings and expenses around buying a house, and keep using it afterwards for other goals (vacations, big purchases). Later, it ingests **KBC CSV exports** to track what is really spent and to keep balances in sync.

The core principle: **reality and plan never mix.** Real transactions (what the bank says happened) live in their own tables and are immutable. Forecast data (what we expect to happen) lives separately, changes constantly, and is never treated as fact. The projection is *computed* from the two.

### Context: the house purchase timeline

The first scenario the app must model well:

1. Loan approval (milestone, no cash flow by itself)
2. Pay 10% of the value to the immo makelaar
3. Wait for the notary to finalize the akte (waiting period, uncertain date)
4. Pay the notary (fees, taxes, remaining amounts) and sign the final akte
5. After ownership: appliances, furniture and other one-off expenses

Dates in this chain are uncertain, so the app must make it easy to shift a milestone and instantly see the effect on the balance curve.

## 2. Scope

### In scope (MVP)

- Login for multiple users plus one admin; everyone sees and edits the same shared planner
- Two or more real accounts (e.g. main account, savings account), each with a current balance entered manually
- Manual incomes and expenses on any date, past or future
- Recurring items (salary, insurance, subscriptions) and one-off items
- Transfers between our own accounts (not counted as income or expense)
- A projected balance chart per account and combined, with a low-balance warning
- Agenda entries (e.g. "loan approved", "akte signed") shown on the timeline

### In scope (later phases)

- Virtual savings accounts (earmarked parts of a real account) with their own balance, income allocation and goals
- Goals on agenda entries, rated by how likely the forecast is to meet them
- KBC CSV import, deduplication and automatic balance sync
- Categories and rules to categorize imported transactions
- Spending analytics per category and month, used to propose realistic budgets
- Multiple forecast scenarios (e.g. "akte in March" vs "akte in May")

### Out of scope

- Live bank connections (PSD2/open banking aggregation)
- Investment tracking, tax filing, multi-currency
- Public/multi-tenant hosting: one instance serves one household
- Per-user data separation or permissions: all users share one planner, and the admin role only manages accounts and passwords

## 3. Key features

### 3.1 Accounts and balances

- Create accounts with name, type (checking/savings), IBAN, and currency (EUR).
- Each account has a **current balance**, derived as follows:
  - Before any import: a manually entered **balance snapshot** (date + amount).
  - After imports: the balance-after value of the most recent real transaction.
- The app always shows "balance as of \<date>, source: manual / KBC import" so staleness is visible.

### 3.2 Forecast items

A forecast item describes something we expect to happen:

- Type: income, expense, or transfer
- Account (and target account for transfers), amount, description, category
- Start date, optional end date, and recurrence (none, weekly, monthly, yearly, every N months, specific day of month)
- Per-occurrence overrides: skip, move, or change the amount of a single occurrence without touching the series
- Certainty flag (confirmed vs. estimate) so the chart can show best/worst case

Items dated in the past are allowed, so we can record incomes that already happened before the first import.

### 3.3 Projection engine

The projection is computed, never stored as truth:

`projected balance(date) = latest real balance + sum of forecast occurrences after that balance's date, up to date`

- Occurrences are generated from recurrence rules on demand.
- Forecast occurrences that have already been matched to a real transaction (see 3.6) are dropped so nothing is double counted.
- Output: daily/weekly balance series per account and per virtual account (plus the unallocated remainder), minimum balance in the period, and the first date any account drops below a configurable floor.

### 3.4 Financial agenda, goals and virtual accounts

An agenda entry is a dated item in one generic list. It is either a plain marker (a milestone such as "loan approved") or it carries a **goal**: a condition the forecast must meet on or by that date.

- **Goal types:** *pot target* (a virtual account reaches an amount), *cash check* (a pot or the unallocated remainder of a specified backing account covers a payment on its due date, such as the 10% to the makelaar), and *floor* (a balance never drops below an amount during a period).
- **Cash-check and floor source:** each `cash_check` or `floor` goal uses exactly one source: a virtual pot identified by `target_virtual_account_id`, or the unallocated remainder of a backing account identified by `target_account_id`. For the unallocated remainder source, `target_account_id` supplies backing-account context only; it does not mean or refer to the account's total balance.
- **Pot target:** a `pot_target` goal requires `target_virtual_account_id` to identify the virtual account being measured.
- **Margin:** every goal shows its margin (projected minus target, in euro) and, when short, the extra monthly saving that would close the gap.
- **Scenario-bound:** entries move with the scenario, so shifting the akte date shifts every goal attached to it.
- **House template:** a reusable template pre-creates the chain from section 1 with placeholder amounts.
- **Template milestone rounding:** holiday/trip milestone targets use cumulative integer floor division (`target_cents * milestone_index / milestone_count`) for linear, exact-cent targets; the final milestone is always the exact target. For a 10001-cent target across 3 milestones, the per-milestone increments are 3333, 3334, and 3334 cents.

**Likelihood rating.** Each goal is evaluated against three versions of the same forecast and rated by where it passes.

| Rating | Passes in | Reading |
| --- | --- | --- |
| On track | pessimistic, expected, optimistic | Holds even if things go badly |
| Likely | expected, optimistic | Holds if the plan is realistic |
| At risk | optimistic only | Needs luck or a change of plan |
| Off track | none | The plan must change |

The pessimistic case uses the low value for estimated incomes, the high value for estimated expenses, and delays incomes by their slack days. The optimistic case does the reverse, and the expected case uses the amounts as entered. Confirmed items never vary, so each forecast item gets an optional low/high range and slack in days beside its certainty flag. A later refinement can replace the three cases with a simulation that returns a probability.

**Virtual accounts (earmarked savings).** A virtual account is a named pot, such as House or Vacation 2027, that earmarks part of one real account's money. It holds no money of its own.

- Each pot is backed by exactly one real account.
- Money enters a pot through allocations: a manual move ("set aside 300 for the vacation"), a fixed amount or percentage of an income item (for example 10% of every salary), or a planned recurring allocation.
- An expense tagged to a pot is paid from that pot; an untagged expense is paid from the unallocated remainder.

**No double counting.** A real account's balance is split, never added to:

```latex
B_{account} = \sum_{i} P_{i} + U
```

Here each P is the balance of a pot backed by the account and U is the unallocated remainder, the money that is actually free to spend. A goal points at exactly one pot or at the unallocated remainder, never at the account total, so one euro cannot satisfy two goals. Goals that share a pot are checked cumulatively by due date. If the pots add up to more than the account holds, U turns negative and the app flags the over-allocation instead of hiding it.

### 3.5 KBC import (phase 2)

- Upload a CSV; the parser maps KBC columns to the internal transaction format via a configurable column mapping (verify against a real export before building).
- **Deduplication**: re-importing overlapping periods must never create duplicates (see section 5).
- **Balance sync**: the balance-after column of the newest transaction becomes the account's current balance.
- **Integrity check**: for consecutive rows, `balance_after(n) = balance_after(n-1) + amount(n)`. A mismatch means missing rows and is surfaced as a warning with the date range of the gap.
- Import preview screen: new rows, duplicates skipped, balance change, warnings. Nothing is written until confirmed.

### 3.6 Reconciliation: plan vs. reality

- After an import, the app suggests matches between real transactions and forecast occurrences (same account, similar amount, date within a window, similar description).
- Confirmed matches mark the occurrence as realized; unmatched forecast items in the past are flagged ("expected but did not happen").
- This feedback loop is what improves the forecast over time.

### 3.7 Categories and analytics (phase 3)

- Hierarchical categories (Housing, Groceries, Insurance, Leisure, ...).
- Rules: "counterparty contains X → category Y", applied on import; manual correction creates or updates a rule.
- Reports: spend per category per month, averages, trends, top counterparties, and a "typical month" figure to seed forecast items.

## 4. Proposed tech stack

The stack mirrors the Skillet recipe app (FastAPI, Next.js, PostgreSQL), so its Dockerfiles, CI workflow and deployment steps can be reused almost unchanged.

| Layer | Choice | Why |
| --- | --- | --- |
| Database | **PostgreSQL 16** | Strong integrity (constraints, transactions), exact integer money, easy backups with `pg_dump`. |
| Backend | **Python 3.13 + FastAPI**, served by uvicorn | Async API with generated OpenAPI docs; same as Skillet. |
| ORM / migrations | **Async SQLAlchemy + Alembic** | Versioned migrations in git, applied automatically on start (see below). |
| Validation | **Pydantic v2** | One model layer for API input, CSV rows and settings. |
| Recurrence | **python-dateutil `rrule`** | Tested recurrence rules (RFC 5545) instead of home-grown logic. |
| Auth | **FastAPI Users** | Same library as Skillet: cookie sessions, password hashing, user management. |
| Frontend | **Next.js (React, TypeScript)** | Same as Skillet; talks to the API on the same origin. |
| Data fetching | **TanStack Query** | Caching and instant refresh of the projection after edits. |
| Charts | **Recharts** | Balance curves with agenda markers, stacked pot split. |
| UI kit | **Tailwind CSS + shadcn/ui** | Quick, clean forms and tables. |
| CSV parsing | **Python `csv` module + a KBC adapter** | Rows validated with Pydantic; column mapping kept in one place. |
| Quality tooling | **uv, ruff, pyright, pytest**; Node 24 with lint, typecheck and tests | Same checks as Skillet's CI. |
| Packaging | **Docker images** (python:3.13-slim backend, Next.js frontend), `docker-compose.yml`, `.env.example` | One image per service, identical in test and prod. |
| Backups | Nightly `pg_dump` to separate storage | Financial data deserves a real backup. |

### Architecture

- The **Next.js frontend** talks to the **FastAPI backend** over REST on the same origin: a reverse proxy routes `/api` to the backend and everything else to the frontend.
- The backend has five modules: *Ledger* (real data), *Planning* (forecast and agenda), *Allocations* (virtual accounts), *Projection* (pure computation) and *Import* (CSV parsing and reconciliation).
- The Projection module has **no write access**; it only reads Ledger, Planning and Allocations. This enforces the reality/plan separation in code, not just in tables.
- The projection engine is a pure function (inputs to series). Goal evaluation calls it three times, once per case, so it is easy to unit-test, including the pot invariant.
- Authentication is enforced as a dependency on every route; the frontend only holds the session cookie.

### Authentication and users

- Two roles: **admin** and **member**. Members use the planner; only the admin creates accounts and resets passwords.
- All users share one planner. There is no per-user data and no sign-up page.
- The first admin is bootstrapped from environment variables on first start; the admin creates the other accounts in an admin page.
- A password reset sets a temporary password that must be changed at next login.
- Cookie sessions (HttpOnly, Secure, SameSite), strong password hashing, and rate-limited login.
- Rows record `created_by` and `updated_by` for transparency, without restricting access.

### Secrets and configuration (public repository)

The repository contains variable names, never values.

- All configuration comes from environment variables, read once into a typed settings class (Pydantic Settings). The app refuses to start when a required secret is missing or still a placeholder.
- `.env.example` lists every variable with dummy values; the real `.env` is git-ignored.
- Secrets (database password, session signing key, bootstrap admin password) live in the private deployment repository and GitHub secrets, and are injected at deploy time.
- Images never contain secrets, so the same image runs in test and prod. The frontend calls the API through a relative `/api` path, so no environment-specific URL is baked in at build time.
- Secret scanning in CI plus a pre-commit hook (for example gitleaks). `.gitignore` covers `.env`, `*.csv` and database dumps.
- Tests and screenshots use synthetic data only; real KBC files are never committed.

### Containers, CI/CD and deployment

1. **CI** (GitHub Actions on `develop` and `main`): backend with uv, ruff, pyright and pytest against Postgres 16; frontend with Node 24, lint, typecheck, tests and build.
2. **Images:** after a green run, a Docker job builds the backend and frontend images and pushes them to GHCR, tagged with the version and commit SHA.
3. **Deploy:** the private deployment repository holds the compose file and per-environment variables. Its self-hosted runner pulls the new images and restarts the stack over SSH on `test-docker.local`; prod follows the same path later, on a button press.
4. **Migrations:** the backend container runs `alembic upgrade head` before uvicorn starts, so every deploy applies schema changes automatically. A failed migration stops the start and the container reports unhealthy. Take a `pg_dump` before each deploy.
5. **Stack:** `db` (Postgres with a volume), `backend` and `frontend`, with health checks and an `/api/health` endpoint. The shared Caddy on port 80 routes this app to the two containers.

## 5. Data model (high level)

### Shared reference tables

- `users` (id, email, display\_name, hashed\_password, role: admin | member, is\_active, must\_change\_password)
- `accounts` (id, name, type, iban, currency, is\_active)
- `categories` (id, parent\_id, name)
- `category_rules` (id, category\_id, match\_field, pattern, priority)

### Real data (ledger): immutable facts

- `balance_snapshots` (id, account\_id, as\_of\_date, balance\_cents, source: manual | import)
- `import_batches` (id, account\_id, filename, file\_hash, imported\_at, row\_count, date\_from, date\_to)
- `transactions` (id, account\_id, import\_batch\_id, booking\_date, value\_date, amount\_cents, balance\_after\_cents, counterparty\_name, counterparty\_iban, description, bank\_reference, sequence\_in\_file, dedupe\_key UNIQUE, category\_id, raw\_row JSONB)

Notes:

- Money is stored as **integer cents**, never floats.
- `dedupe_key` is built from account + booking date + amount + balance\_after + bank reference/description; it makes re-imports idempotent. Including `balance_after` disambiguates otherwise identical payments on the same day.
- `raw_row` keeps the original CSV line so parsing can be improved and re-run later.
- Real transactions are never edited, only categorized. Corrections come from a new import.

### Virtual accounts (household bookkeeping)

Pots are not bank facts, so they get their own tables. They split a real balance and never change it.

- `virtual_accounts` (id, backing\_account\_id, name, kind, is\_active)
- `pot_allocations` (id, virtual\_account\_id, date, amount\_cents, kind: allocate | release, note): money we actually earmarked, positive into the pot and negative out of it
- Pot balance = sum of its allocations, minus real transactions tagged to the pot, plus planned allocations and tagged expenses in the projection
- `transactions.virtual_account_id` (nullable): an imported or manual real expense paid from a pot

### Phase 2 starter plans and template ownership

Starter templates create working plans, never invented financial facts. Required
inputs come from the user: a holiday/trip plan requires a total target, final
deadline, cadence/interval, and number of saving milestones; a home-cost plan
requires a fixed monthly savings amount and a payday date. Template previews
show generated milestones or dated expense items before apply.

Goals belong to virtual savings accounts. A holiday/trip application generates
evenly spaced cumulative `pot_target` milestones from zero toward the target;
separate applications may target the same existing pot. A home-cost application
creates or reuses the pot, adds dated expense forecasts, and may attach a fixed
allocation rule to an existing recurring source forecast item. Its payday
`cash_check` goal records an exact zero-balance assessment for the selected
virtual savings pot. A positive or negative pot balance does not pass.

Every template-created row carries a template key and application ID. Replace
is allowed only after `replace_confirmed=true` and removes only rows owned by
that application: virtual account, forecast items, agenda goals, allocation
rules, and pot allocations. Existing shared/user-created pots and plan rows are
never removed. Replacement runs in one database transaction where practical.

### Plan data (forecast): disposable and frequently changing

- `scenarios` (id, name, is\_default, created\_at)
- `forecast_items` (id, scenario\_id, account\_id, transfer\_to\_account\_id, virtual\_account\_id, kind: income | expense | transfer, description, amount\_cents, amount\_low\_cents, amount\_high\_cents, slack\_days, category\_id, start\_date, end\_date, recurrence\_rule, is\_confirmed)
- `forecast_overrides` (id, item\_id, occurrence\_date, action: skip | move | change, new\_date, new\_amount\_cents)
- `forecast_matches` (id, item\_id, occurrence\_date, transaction\_id): the **only** link between plan and reality
- `allocation_rules` (id, scenario\_id, virtual\_account\_id, source\_item\_id, mode: fixed | percent, value, start\_date, end\_date): planned money flowing into a pot, e.g. 10% of each salary. For `fixed`, `value` is a positive integer number of cents. For `percent`, it is a positive integer number of basis points from 1 to 10000 (10000 = 100.00%).
- `agenda_entries` (id, scenario\_id, title, date, notes, goal\_type: none | pot\_target | cash\_check | floor, target\_virtual\_account\_id, target\_account\_id, goal\_amount\_cents, window\_start, window\_end, priority): `pot_target` requires `target_virtual_account_id`; `cash_check` and `floor` each select exactly one source, either `target_virtual_account_id` for a pot or `target_account_id` for that account's unallocated remainder. For the latter, `target_account_id` is backing-account context only and never means the total account balance. Priority defaults to 0 and is bounded to 0..100; higher integers are evaluated and shown first.

Because forecast tables never reference ledger tables except through `forecast_matches`, you can wipe or duplicate a scenario at will without touching real data.

### Current balance logic

1. Take the latest `transactions` row for the account (ordered by booking date, then sequence) and use its `balance_after_cents`.
2. If none exists or a manual snapshot is newer, use the latest `balance_snapshots` row.
3. Never store a "current balance" column that can drift; always derive it.

## 6. Key user flows

1. **Setup:** log in as admin, create an account for each person, add the real accounts with their current balances, then add salary and fixed costs as recurring items.
2. **Pots:** create a virtual account such as House, allocate part of each income to it (fixed or percentage), and give it a goal.
3. **House plan:** apply the house template, adjust amounts and dates, and read the balance curve, the unallocated money, and each goal's rating before every payment.
4. **What-if:** duplicate the scenario, move the akte date, and compare the curves and ratings side by side.
5. **Import:** upload KBC CSV, preview, confirm, balances update, review suggested plan matches, and categorize unknown counterparties.
6. **Ongoing:** monthly check of plan vs. actual, adjust the forecast, and add new goals (vacation) with their own pot.

## 7. Non-functional requirements

- **Correctness over cleverness:** integer cents, timezone-safe date-only fields (no timestamps for bookings), unit tests for recurrence, projection, the pot invariant and goal rating.
- **Privacy and secrets:** self-hosted, no third-party analytics, HTTPS via reverse proxy, access over VPN only; the public repository holds no credentials or real data (see section 4).
- **Auditability:** import batches are recorded and can be rolled back as a unit.
- **Reproducible deploys:** immutable images, automatic migrations, and one configuration path per environment.
- **Backup/restore:** documented and tested.
- **Performance:** trivial at this data size (tens of thousands of rows); no caching layer needed.

## 8. Phased roadmap

| Phase | Deliverable |
| --- | --- |
| 0 – Foundation | Repo from the Skillet skeleton, Docker images, CI, deploy to `test-docker.local`, automatic migrations, auth with admin, secrets handling, health endpoint |
| 1 – MVP | Accounts, manual balances, forecast items with recurrence, transfers, projection chart, minimum balance warning, agenda entries |
| 2 – Pots and goals | Virtual accounts, allocations and rules, goals on agenda entries, likelihood rating, house template |
| 3 – Import | KBC CSV parser, dedupe, balance sync, integrity checks, import preview and rollback |
| 4 – Insight | Categories and rules, spending reports, plan-vs-actual reconciliation |
| 5 – Planning+ | Scenario comparison, vacation planning, simulation-based probabilities |

## 9. Risks and open questions

- **KBC CSV format:** exact columns, delimiter, encoding, and whether the savings account export has the same layout. Get a sample file (kept out of git) before designing the parser.
- **Pending/unbooked transactions:** exports contain booked transactions only, so the balance lags reality by a few days.
- **Ordering of same-day transactions:** the balance chain relies on row order in the file; the parser must preserve it.
- **Past manual entries vs. imports:** decide whether manually entered past incomes should later be matched to imported rows (recommended: yes, via reconciliation) or discarded.
- **House costs:** notary fees, registration duties and loan-related costs should be confirmed with the notary and bank and entered as estimates until then.
- **Mortgage repayments:** after purchase, the monthly loan payment becomes the largest recurring expense; model it as a normal recurring item with its own start date.
- **Rating ranges:** the three-case rating needs sensible low/high ranges. Start with a default percentage per category and tune it after a few months of real data.
- **Pots vs. bank reality:** allocations are bookkeeping, so untagged real spending shrinks the unallocated remainder. Decide how imported transactions get tagged to a pot (manual, or by rule).
- **Hosting topology:** a hostname or a path prefix behind the shared Caddy; a prefix needs a Next.js `basePath` set at build time.

## 10. Suggested next steps

1. Export a sample KBC CSV for both accounts and review the real column layout (keep it out of git).
2. Create the repo from Skillet's skeleton: Dockerfiles, CI workflow, compose layout and migration setup.
3. Deploy an empty app with a health endpoint to `test-docker.local` through the pipeline before writing features.
4. Build the schema and migrations for users, accounts, snapshots, forecast items and overrides.
5. Implement and unit-test the recurrence and projection engine, including the pot invariant and three-case goal rating, before any UI.
6. Build the forecast entry UI and the balance chart; use it for the house plan right away.

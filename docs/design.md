# Lookout v2 – Design

*v2.1 · 2026-12-23 · replaces the phase-1 design (real accounts with pots, allocation rules and goal types)*

A self-hosted planner for one household. Monthly savings flow down a priority
waterfall into colour-coded virtual **envelopes**. Once a month the household
enters its bank balances; the app compares them with the plan and lets you
spread any difference over the flexible envelopes.

Design goal: **dead simple and visual**. Every screen is a chart, a list or a
short form. If a feature needs an explanation, it is too complicated.

## 1. Core ideas

| Idea | Rule |
| --- | --- |
| One total | Real bank accounts only supply the actual total at month close. Envelopes are never linked to a bank account. |
| People and save % | Each person has a net monthly income and a save percentage. The rest is day-to-day money (food, parking) that the app does not track. |
| Envelopes | Virtual pots with a colour, a type, a rule and a priority. Their balances always add up to the actual total after a close. |
| Waterfall | Each month the savings pay the locked envelopes first; flexible envelopes then share the rest (section 3). |
| Month close | Enter balances, tick the big expenses, spread the difference. Locked envelopes never move. |
| Start date | Optional on every envelope: until the budget month of that day it takes nothing and misses nothing, so future goals and loans can be planned now. |
| Starting point | Before the first close: today's bank balances; what envelopes do not already hold becomes Buffer's opening balance. |
| Goals end | A goal or purchase with a date saves until its budget month and is spent then. Closing that month settles what is left (or missing) with Buffer and archives the envelope; undoing the close restores it. Archived envelopes stay in the history chart. |
| Buffer | Built-in envelope, cannot be deleted. Takes whatever is left over, including unspent day-to-day money. |
| Budget month | Starts on a household day (1–28). With 10, "December" runs 10 Dec – 9 Jan, so a pay day around the 27th, one around the 7th of the next month and the loan payment all fall in one month. |

## 2. Envelope types

| Type | Example | Rule | Locked | Extra |
| --- | --- | --- | --- | --- |
| Fixed costs, paid every month | Home loan, rent | Fixed € per month | Yes | Spent in the same month; the balance stays at €0 |
| Fixed costs, saved for bills | Energy, insurance | Fixed € per month | Yes | Builds up; planned bills are paid from it |
| Savings goal | Vacation, renovation | Fixed € (€0 allowed), % of free savings, or remainder | No | Optional target (cap), milestones and goal date; with a goal date it is spent in that month and ends |
| One-time purchase | New phone | Fixed € per month (€0 allowed), suggested from target, date and what is already saved | No | Purchase is a planned expense; the leftover goes to Buffer and the envelope ends in its month |
| Buffer | Buffer | Takes what is left | No | Exactly one, built in |

**One-time income** (holiday pay, year-end bonus, tax refund) is not an
envelope: it is a planned income. Without an envelope it joins that month's
waterfall; with an envelope it goes straight into it.

## 3. The monthly waterfall

```mermaid
flowchart TD
  P1[Person A net income] -->|save %| S[Savings this month]
  P2[Person B net income] -->|save %| S
  P1 -.->|rest| D[Day-to-day, not tracked]
  P2 -.->|rest| D
  OI[One-time income without envelope] --> S
  S --> L[1. Locked envelopes, by priority: fixed €]
  L --> F[Free savings = what is left]
  F --> X[2. Flexible fixed € and % envelopes, by priority<br/>every % is a share of the same free savings]
  X --> R[3. Remainder envelopes split the rest evenly]
  R --> B[4. Buffer gets the rest]
```

1. **Savings** = Σ (net income × save %) + one-time incomes without an envelope.
2. **Locked** envelopes take their fixed amount, in priority order.
3. **Free savings** = what is left. Every flexible fixed or % envelope takes its
   amount, in priority order; every % is computed on that same free total, so
   moving an envelope up or down does not change its share. Order only matters
   when money runs short; the lowest priorities then get less and are flagged.
4. **Remainder** envelopes split the rest **evenly**. An envelope with a target
   never receives more than it needs to reach it; its share passes to the
   others, then to Buffer.
5. **Fixed costs paid every month** spend what they received. **Planned
   expenses** of the month are subtracted from their envelope. A negative
   balance is flagged.

A planned item, milestone or purchase date belongs to the budget month that
contains its date: with months starting on the 10th, 5 February counts in
January.

Targets cap savings goals and one-time purchases. A one-time purchase receives
nothing after the month of its target date.

## 4. Month close

```mermaid
flowchart LR
  A[Month ends] --> B[Enter balance per real account]
  B --> C[Tick the planned expenses that happened<br/>adjust amounts]
  C --> D{Actual total − planned total}
  D -->|"|diff| ≤ €50"| E[Into Buffer]
  D -->|larger| F[Sliders over flexible envelopes<br/>must add up to the difference]
  E --> G[Month locked]
  F --> G
```

- A month can be closed once it has ended (from the 10th of the next month
  when months start on the 10th). The balances are those of that day, after
  both pay days.
- The list of expenses to tick contains the fixed costs paid every month (the
  loan) and the planned expenses of the month.
- **Planned total** = envelope balances at the start of the month + this month's
  waterfall allocations − ticked expenses.
- **Difference** = actual total − planned total. It covers income that differed
  from plan, unspent or overspent day-to-day money, and anything unplanned.
- Up to €50 goes to Buffer automatically. A larger difference must be spread
  over the non-locked envelopes; the server refuses a close where the
  adjustments do not add up to the difference or touch a locked envelope.
- A close writes **moves**: `saved` (waterfall), `income` (direct income),
  `spent` (ticked expenses) and `rebalance` (the difference). Only the latest
  close can be undone.
- Months are closed in order; the first close can be any month.
- The close of a goal's month lists the goal as an expense (what it holds,
  minus planned expenses on it) to correct to the real cost. After the close,
  the rest moves to Buffer (`rebalance` moves of that close) and the envelope
  is archived with `finished_close_id`, so undo can bring it back.

Between closes, money can be moved between envelopes at any time (a
`transfer`: two moves that add up to zero).

## 5. Data model

```mermaid
erDiagram
  people { text name int net_income_cents int save_bp int sort_order }
  household { int month_start_day }
  envelopes { text name text kind text rule_mode int rule_value int priority text color int target_cents date target_date date start_date int opening_balance_cents bool is_archived bool spend_monthly int finished_close_id }
  milestones { int envelope_id text title date date int amount_cents }
  planned_items { int envelope_id text direction text title int amount_cents date date text repeat date end_date }
  real_accounts { text name int sort_order bool is_active }
  month_closes { date month int actual_total_cents int planned_total_cents }
  close_balances { int close_id int real_account_id int balance_cents }
  moves { int close_id int envelope_id int amount_cents text reason int planned_item_id date date text note }
  envelopes ||--o{ milestones : has
  envelopes ||--o{ planned_items : "paid from / into"
  envelopes ||--o{ moves : "balance ="
  month_closes ||--o{ moves : writes
  month_closes ||--o{ close_balances : stores
  real_accounts ||--o{ close_balances : "balance of"
```

- Money is integer **cents**; percentages are integer **basis points**
  (8000 = 80%). Months are stored as the first day of the month.
- `envelopes.kind`: `fixed_costs | savings_goal | one_time_purchase | buffer`.
  `rule_mode`: `fixed | percent | remainder | none` (buffer only). Locked =
  `kind = fixed_costs`, which only allows `fixed`. `spend_monthly` (fixed
  costs only) pays the allocation out in the same month.
- `start_date` (optional, any envelope) is the day saving starts; the engine
  maps it to its budget month and must not lie after `target_date`.
- `household` has exactly one row; `month_start_day` is 1–28 (default 1).
  Budget months are stored as the first day of the calendar month they start in.
- Envelope balance = `opening_balance_cents` + Σ moves. No balance column that
  can drift.
- `planned_items.direction`: `in | out`; `repeat`: `none | monthly | yearly`.
  An `out` item needs an envelope; an `in` item without one joins the waterfall.
- `moves.reason`: `saved | income | spent | rebalance | transfer`. Transfers
  have no close.
- Users, roles and sessions are unchanged from phase-1 (FastAPI Users, cookie
  sessions, one bootstrap admin).

## 6. Engine

`backend/app/engine.py` is a pure function: plain dataclasses in, monthly
series out. It has no database access and no clock; the caller passes the first
month.

- **Input:** people, envelopes (with their current balance), planned items,
  first month, number of months.
- **Output per month:** savings, free savings, per envelope: allocated,
  received income, spent, balance after, shortfall; flags for negative
  balances.
- **Milestones:** the projected balance of the envelope at the end of the
  milestone's month, before that month's expenses. Status: `reached` (≥ target),
  `close` (≥ 90%), `short`. When short, the extra € per month that would close
  the gap.
- The projection starts the month after the latest close, from the current
  envelope balances. Closed months come from the stored moves, so the chart
  shows actual history and plan on one axis.

## 7. API

All routes need a logged-in user; only user management needs an admin.

| Route | Purpose |
| --- | --- |
| `GET/POST/PATCH/DELETE /api/people` | Incomes and save % |
| `GET/PATCH /api/household` | Day the budget month starts |
| `GET/POST/PATCH/DELETE /api/envelopes`, `PUT /api/envelopes/order` | Envelopes and priority order; delete archives an envelope with history and moves its balance to Buffer |
| `POST /api/transfers` | Move money between two envelopes |
| `GET/POST/PATCH/DELETE /api/milestones` | Milestones per envelope |
| `GET/POST/PATCH/DELETE /api/planned` | Planned expenses and incomes |
| `GET/POST/PATCH/DELETE /api/real-accounts` | Bank accounts (name only) |
| `GET /api/projection?months=12` | Chart data: closed months + plan, milestones with status, flow of the next month |
| `GET /api/closes`, `GET /api/closes/preview?month=YYYY-MM`, `POST /api/closes`, `DELETE /api/closes/latest` | Month close |

## 8. Screens

Style: ice ground `#dff1f7`, ink `#06222e`, one hot pink accent `#ff2e7e`;
Space Grotesk headings, Inter body; every envelope has its own flat colour.

| Screen | Content |
| --- | --- |
| Dashboard | Key figures, stacked chart of envelope balances (closed months + plan), next month's savings as a coloured bar, upcoming milestones |
| Envelopes | Priority list with up/down, the waterfall of next month, **+ Envelope** dialog (name → type → amount and date) |
| Agenda | One lane per envelope with milestones coloured by status and planned expenses; add milestone or planned item |
| Month close | Balances → tick expenses → difference → sliders → confirm; history with undo of the latest close |
| Settings | People (income, save %), the day our month starts, real accounts, users (admin) |

## 9. Delivery

| Step | Content |
| --- | --- |
| 1 | Engine with unit tests; new tables and migration replacing the phase-1 planning tables |
| 2 | API for people, envelopes, milestones, planned items, real accounts, projection |
| 3 | Month close with rebalance |
| 4 | Frontend: dashboard, envelopes, agenda, month close, settings |
| Later | KBC CSV import to fill the month close; spending categories |

## 10. Non-functional rules (unchanged)

- Self-hosted; no third-party analytics; HTTPS through the reverse proxy.
- No credentials or real data in the repository; configuration comes from
  environment variables; the app refuses placeholder secrets.
- Docker images per service; migrations run on container start; CI runs
  ruff, pyright, pytest against Postgres 16, and lint, typecheck, tests and
  build for the frontend.

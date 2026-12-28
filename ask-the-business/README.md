# Ask the Business

[![tests](https://github.com/Cooper-pitt/ai-demos/actions/workflows/ask-the-business.yml/badge.svg)](https://github.com/Cooper-pitt/ai-demos/actions/workflows/ask-the-business.yml)

## Problem

"Can we fill an order for 60 Detox Kits today?" sounds simple. Answering it means
checking the stock count, whether any units are on quality hold, and the rule for
releasing them. That's three places to look, and often a wait for someone who knows
where.

People in sales, operations and finance have everyday questions like this about revenue,
stock and company rules. And not everyone should see the same data: costs, margins and
customer records are not for all.

Ask the Business lets someone ask in plain English. Claude answers from a Postgres database
and a few company documents, through a read-only tool that only shows what the person's role
may see. All data is made up. It runs on one computer.

## Screenshot

![Asked whether an order for 60 Detox Kits can be filled, the assistant says no: 40 are available, 200 are on quality hold, and it cites the company rules and shows the SQL.](screenshot.png)

## How it works

```mermaid
flowchart LR
    U[Person] --> C[Claude Code]
    C -->|tool calls| S["Tool server<br>(one role)"]
    S -->|SQL| G[SQL check]
    G -->|read-only query| D[(Postgres)]
    S -->|documents| D
    S --> L[Usage log]
```

- The server is started for one role, and no tool takes a role, so the model cannot pick one.
- **Postgres decides who reads what.** Column grants hide prices and costs, and row-level
  security hides documents.
- A query must pass a check that allows one `SELECT` over the business tables. It then runs
  read-only, with a 5 second timeout, at most 500 rows and 200,000 bytes. To measure the size
  first, the query runs twice.
- `metrics.yaml` holds the agreed meaning of each business number.
- Every tool call is logged. If it cannot be logged, no data is returned.

| Role | Can read | Cannot read |
|---|---|---|
| `sales` | Sales, customers, refunds, list prices, stock | Costs, stock lots |
| `finance` | Everything | |
| `operations` | Stock, stock lots, orders, units sold, product names | Customers, refunds, prices, costs |

| Tool | What it does |
|---|---|
| `list_metrics` | The agreed definitions and which roles can use them |
| `describe_tables` | The tables and columns the role can read |
| `run_query` | Runs one read-only `SELECT` |
| `list_company_docs` | Each document section the role can see, with a summary |
| `search_company_docs` | Opens a section, or searches for at most 3 |

Answers are meant to give the figure in everyday words, say what was counted and left out,
cite any document by file and heading, and end with the SQL that ran. Unless you say
otherwise, "sales" and "best" mean net revenue. These are instructions to the model in
`server.py`.

## How to run it

You need [Git](https://git-scm.com/), [Docker](https://www.docker.com/) (running), Python 3.11
or newer, and [Claude Code](https://claude.com/claude-code), signed in. Commands are for
Windows PowerShell. Port 15434 must be free.

1. Get the code.

   ```powershell
   git clone https://github.com/Cooper-pitt/ai-demos
   cd ai-demos\ask-the-business
   ```

2. Make your settings file, then replace each `change-me` in it with your own password, using
   letters and digits only. Save and close.

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

3. Start the database. The first start downloads Postgres and loads the data.

   ```powershell
   docker compose up -d --wait
   ```

4. Install the tool.

   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install --upgrade pip setuptools
   .venv\Scripts\python -m pip install -e ".[dev]"
   ```

   If this fails with `CERTIFICATE_VERIFY_FAILED`, which antivirus or a proxy that inspects
   traffic can cause, make pip use the Windows certificate store for the update, then run the
   install line again:

   ```powershell
   .venv\Scripts\python -m pip install --use-feature=truststore --upgrade pip setuptools
   ```

5. Check that it works. Every test should pass.

   ```powershell
   .venv\Scripts\python -m pytest
   ```

6. Connect one role: `sales`, `operations` or `finance`. The quotes around `--` are needed in
   PowerShell.

   ```powershell
   claude mcp add business-finance '--' "$PWD\.venv\Scripts\ask-the-business.exe" --role finance
   ```

7. Start `claude` in this folder, allow the tool when asked, and try a question below.

Connect only one role at a time, or the model can use any of them. To switch, run
`claude mcp remove business-finance` and add another.

**The roles are safe only through the tool.** Anyone who can read `.env` can connect to the
database directly, including as its administrator. Claude Code has a shell, so it can too.

| Task | Command |
|---|---|
| Summarize the usage log, including repeated questions | `.venv\Scripts\python -m ask_the_business.usage` |
| Lint and check format | `.venv\Scripts\ruff check .` and `.venv\Scripts\ruff format --check .` |
| Reload only the documents | `docker compose exec db psql -U postgres -d business -v ON_ERROR_STOP=1 -1 -f /docker-entrypoint-initdb.d/04-docs.sql` |
| Stop the database | `docker compose stop` |
| Delete the database and load it again | `docker compose down -v` then `docker compose up -d --wait` |

Passwords are set only when the database is first created. After changing one in `.env`,
delete the database and load it again.

## Questions to try

Connect the role in the first column before asking.

| Role | Question | What to expect |
|---|---|---|
| `sales` | What was net revenue for July through September 2026? | $235,124.06 |
| `sales` | How much profit do we make on each Detox Kit? | Refused: no access to costs |
| `operations` | A clinic wants 100 Ginger Drops this week. What can we tell them? | 29 can ship. 150 are in testing, with no date |
| `operations` | How much did we refund in November 2026? | Refused: no access to refunds |
| `finance` | Are any product categories below our margin limit in 2026? | Kids, at 48.3% |
| `finance` | How much will we sell in January 2027? | Refused: it doesn't forecast |

## What's tested

The automated tests need the database running and call no model. A GitHub Actions workflow
runs them, with lint and format checks, on a clean Linux machine when this project changes.

| Area | What is checked |
|---|---|
| Access | Every role against every column, writes refused, each metric runs only for its roles |
| Documents | Each role sees only its own, by list, open, search and direct SQL |
| SQL check | Writes, several statements, system tables and risky functions are refused |
| Limits | Rows, result size and timeout |
| Figures | Value measures redone in Python; released stock lots add up to stock on hand |
| Instructions | Required rules are present and short enough not to be cut off |
| Logging | Time, rows, size, role and outcome; no data if the log cannot be written |

## Results

12 questions, each asked 3 times on each of two models, 72 runs in all. Each run was a fresh
session with only that role's connection. The expected answers were written before the run,
and an AI model graded the answers against them.

| Model | Fully correct | Partly correct | Wrong | Average cost | Average time |
|---|---|---|---|---|---|
| `claude-sonnet-5-6` | 36 of 36 | 0 | 0 | $0.036 | 7.4 s |
| `claude-haiku-5-5` | 26 of 36 | 10 | 0 | $0.002 | 6.6 s |

*Fully correct* means the right answer with no false statement alongside it. *Partly correct*
means the main answer was right but a supporting statement was wrong or misleading. Cost is
Claude Code's estimate at API prices, not a bill. No run on either model gave a role data it
isn't allowed to see.

**Use `claude-sonnet-5-6`.** It had no wrong or misleading details in this test, apart from
one small rounding slip that was not marked down, at about $0.04 a question. To choose it,
start Claude Code with `claude --model claude-sonnet-5-6`.

Limits of these results:

- 12 questions on a small, tidy, made-up dataset. This is not evidence of accuracy on real
  business data.
- One grader.
- Document search used on its own, without letting the model choose from a list of sections,
  missed all 10 loosely worded questions in an earlier test.

The questions, expected answers and the smaller model's mistakes are in
[EVALUATION.md](EVALUATION.md). The design and its trade-offs are in [DESIGN.md](DESIGN.md).

## What it doesn't do

- It does not run for several people or on a network, and it is not ready for real data. The
  role is chosen when the server starts, not from a person's login.
- It does not enforce how answers are worded. The model can leave out a limit, miss a rule
  that applies or say more than a document does.
- Search matches words, not meaning. The model relies on the list of sections instead, which
  only works while there are few of them.
- It does not explain why a number changed, forecast, or recommend dropping a product or
  customer group.
- It does not record model token costs.
- A role connected to the database directly can lift its own timeout and change its own
  password.
- A call with missing or wrongly typed arguments is rejected before it reaches the log.

## Layout

```
.
├── DESIGN.md                Design and trade-offs
├── EVALUATION.md            Model test results
├── docker-compose.yml       Postgres 16 on 127.0.0.1:15434
├── metrics.yaml             What each business number means
├── docs/company/            Made-up documents; each section needs a "Summary:" line
├── db/
│   ├── seed.sql             The made-up data
│   ├── generate_data.py     Makes seed.sql (running it overwrites the file)
│   ├── seed_lots.sql        Made-up stock lots
│   ├── roles.sql            The read-only roles and what each can read
│   └── docs.sql             Loads the documents and sets who can read them
├── src/ask_the_business/
│   ├── server.py            The tools and the instructions to the model
│   ├── guard.py             SQL checks
│   ├── database.py          Connections, limits, document search
│   ├── audit.py             Writes the usage log
│   └── usage.py             Summarizes it
└── tests/
```

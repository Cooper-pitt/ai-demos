# Ask the Business

Ask a business question in plain English. Claude answers it by querying a Postgres
database through a read-only MCP server. All data is made up. It runs on one computer only.

## Setup

Needs Docker and Python 3.11 or newer. Run from this folder, in PowerShell.

Copy `.env.example` to `.env` and put your own value on each line, using letters and digits.
Passwords take effect when the database is first created. A database created before the
operations role or stock lots existed must be reloaded (see Commands).

```powershell
docker compose up -d --wait
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

## Connect Claude Code

Pick one role.

| Role | Can read | Cannot read |
|---|---|---|
| `sales` | Sales, customers, refunds, list prices, stock | Costs, stock lots |
| `finance` | Everything | |
| `operations` | Stock, stock lots, orders, units sold, product names | Customers, refunds, prices, costs |

**These roles are safe only through the tool.** Anyone who can read `.env` can connect to
the database directly, including as its administrator, and bypass them.

```powershell
claude mcp add business-sales '--' "$PWD\.venv\Scripts\ask-the-business.exe" --role sales
claude mcp add business-finance '--' "$PWD\.venv\Scripts\ask-the-business.exe" --role finance
claude mcp add business-operations '--' "$PWD\.venv\Scripts\ask-the-business.exe" --role operations
```

The quotes around `--` are needed in PowerShell.
Add only the role you are demonstrating. With several connected, the model can use any of them.
Remove one with `claude mcp remove business-sales`.

Then start `claude` in this folder and ask: *What was net revenue by month in 2026?*

## Answer styles

| Style | When you get it | Example question |
|---|---|---|
| Plain (default) | Any business question | *What were sales in October 2026?* |
| Technical | You ask for the SQL or how it was worked out | *Show me the SQL.* |

A plain answer gives the figure in everyday words, what was counted and any limit, with no
SQL, table names or column names. A technical answer adds the metric, its definition, the
exact SQL and the tables. Unless you say otherwise, "sales" and "best" mean net revenue.

These styles are instructions to the model in `server.py`. Code does not enforce them, and
Claude Code may still show the query in its tool-call panel. Reconnect the server after
changing the wording.

## Layout

```
.
├── docker-compose.yml       Postgres 16 on 127.0.0.1:15434
├── metrics.yaml             What each business number means
├── pyproject.toml           Dependencies and tool settings
├── db/
│   ├── seed.sql             The made-up data (do not edit)
│   ├── generate_data.py     How seed.sql was made (running it overwrites the file)
│   ├── seed_lots.sql        Made-up stock lots, loaded after seed.sql
│   └── roles.sql            The read-only roles and what each can read
├── src/ask_the_business/
│   ├── server.py            The three MCP tools
│   ├── guard.py             SQL checks
│   ├── database.py          Connections, row limit, timeout, startup check
│   └── audit.py             Tool-call log
└── tests/                   No model calls
```

## How a query is checked

1. `guard.check` parses the SQL and refuses anything but one `SELECT` over the seven tables,
   using recognised functions. `version()` and casts that look up system names are refused.
2. Postgres runs it as a role that has only `SELECT`, in a read-only transaction, with a
   5 second timeout. At most 500 rows are returned, and a result over 200,000 bytes is
   refused. To measure that size first, the query runs twice, each
   time with its own timeout.

Every call is written to `logs/tool_calls.jsonl`. If it cannot be written, no data is returned.

## Commands

| Task | Command |
|---|---|
| Test (database must be running) | `.venv\Scripts\python -m pytest` |
| Lint and format | `.venv\Scripts\ruff check .` and `.venv\Scripts\ruff format .` |
| Stop the database | `docker compose stop` |
| Reload the data from scratch | `docker compose down -v` then `docker compose up -d --wait` |

## Limits

- The roles are safe only through the tool. Anyone who can read `.env`, including a client
  with a shell such as Claude Code, can bypass them.
- Connected directly, a role can still lift its own timeout and change its own password.
- This setup is for made-up data on one computer. Do not reuse it for real data.
- A call with missing or wrongly typed arguments is rejected by the MCP library before it
  reaches the log.

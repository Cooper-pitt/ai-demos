# Design

## Problem

People in sales, operations and finance ask everyday questions about revenue, stock and
company rules. Getting an answer usually takes SQL or a colleague who has it, and not
everyone should see the same data.

## Goals

- Answer plain-English questions from the database and a few company documents.
- Show each role only what it may see, even if the model asks for more.
- Show the SQL or cite the document, so an answer can be checked.

Left out on purpose: writing data, forecasts, explaining why numbers changed, advice to drop
a product or customer group, embeddings, a cache, model calls inside the server, and use by
several people over a network. All data is made up.

## How it works

```mermaid
flowchart LR
    P[Person] --> M[Model in Claude Code]
    M -->|five tools| S[Tool server, one role]
    S -->|checked, read-only SQL| D[(Postgres)]
    S -->|list, open, search| D
    S --> L[Call log]
```

The server is started for one role, `sales`, `operations` or `finance`, and logs in to
Postgres as that role. No tool takes a role. The model reads the agreed metrics, writes a
`SELECT`, and gets rows back. For rules, it reads a list of document sections and opens the
ones that apply. The server calls no model.

## Key decisions

**1. The database enforces access.** Column grants hide prices and costs; row-level security
hides document sections.
*Instead of:* checks in Python or instructions to the model.
*Trade-off:* every new table, column or role needs a grant, and a role with hidden columns
gets a refusal for `SELECT *`.

**2. The model writes SQL, which is checked and then run read-only.** The check allows one
`SELECT` over the business tables with recognised functions.
*Instead of:* one fixed tool per question.
*Trade-off:* flexible questions, but the check has to be maintained and may refuse harmless
SQL.

**3. Metrics are defined in one YAML file.** It gives each one's meaning, SQL, limits and
roles, with the slow stock thresholds as settings.
*Instead of:* letting the model decide what "net revenue" means.
*Trade-off:* one place to change, but the model may still write different SQL.

**4. The model lists document sections and opens them.**
*Instead of:* word search alone, or embeddings. In a test, word search alone found nothing
for all 10 loosely worded questions.
*Trade-off:* every section's summary goes to the model, so this stops working when there are
too many to list. Where that happens is unmeasured. A stale summary can hide a section.

**5. Results are limited: 5 seconds, 500 rows, 200,000 bytes.** Size is measured inside
Postgres before rows are sent.
*Instead of:* checking after fetching.
*Trade-off:* a huge value never reaches the server, but each query runs twice.

**6. No log, no data.** Each call that reaches a tool is logged with role, SQL or question,
time, rows, size and outcome.
*Instead of:* logging when possible.
*Trade-off:* every answer leaves a record, but a full disk or a locked log stops the tool.

## Security

| Layer | What it does |
|---|---|
| SQL check | Refuses writes, several statements, system tables, the document schema and risky functions |
| Database role | Can only read, and only its own columns and document sections |
| Transaction | Read-only, with a timeout |
| Start-up check | The server will not start with a role that can write |

The database listens on this computer only.

**What this does not protect against**

- Passwords are in `.env`. Anyone who can read it, including a client with a shell, can
  connect directly, even as administrator.
- A role connected directly can lift its own timeout and change its own password.
- The documents are also plain files in the project folder.
- Whatever a tool returns is sent to the model provider.
- Text in the data or documents could try to instruct the model. The instructions say to
  treat it as data. A test shows such text gains no extra access; whether a model always
  ignores it is unmeasured.
- Rules about wording, such as citing sources, are instructions. Code does not enforce them.

## When something fails

| Failure | What happens |
|---|---|
| Database down at start | The server does not start |
| Database fails during a call | The tool returns an error, which is logged |
| Query refused, too large or too slow | The reason is returned and logged |
| Log cannot be written | No data is returned |
| Missing or wrongly typed arguments | Rejected before the tool runs, and not logged |
| Nothing covers a document question | The tool returns no passages; the model is told to say so |

## How it was tested

- **365 automated tests** with no model calls: access for every role and column, refused
  writes, document visibility, limits, value figures redone in Python, and logging. They also
  run on a clean Linux machine in GitHub Actions.
- **A model test** of 12 questions, 3 times each on two models ([EVALUATION.md](EVALUATION.md)):
  `claude-sonnet-5-6` was fully correct in 36 of 36 runs and `claude-haiku-5-5` in 26 of 36,
  with none wrong. It is small, uses made-up data and had one grader.

Unmeasured: behaviour on real or large data, several users at once, long documents, and how
many documents the list approach can hold.

## Cost and upkeep

- **Model:** about $0.036 a question on Sonnet and $0.002 on Haiku, at 7.4 and 6.6 seconds
  on average. These are estimates at API prices from the model test. The log does not record
  token costs.
- **Running:** one Postgres container and a local process. No other services.
- **A new metric:** edit `metrics.yaml`, and grants if it needs new columns.
- **A new or changed document:** give each section a summary line and reload the documents.
- **Schema changes:** update grants and tests. The database is built from scripts when first
  created; there are no migrations.
- **Instructions:** Claude Code cuts them off at 2 KB and they are close to it, so adding a
  rule means shortening another. A test fails if they go over.

## What would change for real use

- **Identity:** the role would come from the person's work login, mapped to a database role,
  not from how the server was started.
- **Hosting:** a shared server holding the credentials in a secrets manager, with encrypted
  connections, so that no user's machine has a database password.
- **Logs:** kept centrally, protected from change, with a retention period. They hold
  questions and SQL as plain text.
- **Data:** a review of what may be sent to a model provider, migrations and backups.
- **Testing:** a larger set of real questions with more than one grader.
- **Documents:** search that handles many of them, chosen by measuring it.

# Design

## Problem

People in sales, operations and finance ask everyday questions about revenue, stock and
company rules. Answering takes SQL or a colleague who has it, and not everyone should see
the same data.

## Goals

Answer plain-English questions, show each role only what it may see even if the model asks
for more, and show the SQL or cite the document so an answer can be checked.

Left out on purpose: writing data, forecasts, causes, advice to drop products or customer
groups, embeddings, a cache, model calls inside the server, and network or multi-user use.
All data is made up.

## How it works

```mermaid
flowchart LR
    P[Person] --> M[Model in Claude Code]
    M -->|tools| S["Server (one role)"]
    S -->|checked SQL, documents| D[(Postgres)]
    S --> L[Call log]
```

The server is started for one role, `sales`, `operations` or `finance`, and logs in to
Postgres as that role. No tool takes a role. For figures, the model reads the agreed metrics
and writes a `SELECT`. For rules, it lists document sections and opens the ones that apply.
The server calls no model.

## Key decisions

| Decision | Instead of | Trade-off |
|---|---|---|
| **The database enforces access:** column grants for prices and costs, row-level security for documents | Checks in Python or in the instructions | Every new table, column or role needs a grant. `SELECT *` is refused where a column is hidden |
| **The model writes SQL**, which is checked (one `SELECT`, business tables, recognised functions) and run read-only | One fixed tool per question | Flexible, but the check needs upkeep and may refuse harmless SQL |
| **Metrics are defined in one YAML file**, with meaning, SQL, limits and roles | Letting the model decide what a figure means | One place to change, but the model may still write different SQL |
| **The model lists document sections and opens them** | Word search alone, which found nothing for 10 of 10 loosely worded test questions, or embeddings | Stops working when there are too many sections to list (where is unmeasured). A stale summary can hide one |
| **Limits of 5 seconds, 500 rows and 200,000 bytes**, with size measured inside Postgres | Checking after fetching | Huge values never reach the server, but each query runs twice |
| **No log, no data:** each call that reaches a tool is logged with role, query, time, size and outcome | Logging when possible | Every answer leaves a record, but a full disk stops the tool |

## Security

Access is layered: the SQL check, a database role that can only read its own columns and
sections, a read-only transaction with a timeout, and a start-up check that refuses a role
able to write. The database listens on this computer only.

This does **not** protect against:

- Anyone who can read `.env`, including a client with a shell. They can connect directly,
  even as administrator.
- A role connected directly lifting its own timeout or changing its own password.
- Reading the documents as plain files in the project folder.
- Tool results being sent to the model provider.
- A model following instructions planted in data. A test shows planted text gains no extra
  access; whether a model always ignores it is unmeasured.
- A model ignoring rules about wording, such as citing sources. Code does not enforce them.

## When something fails

- **Database down at start:** the server does not start.
- **Database error, refused query or limit reached:** the reason is returned and logged.
- **Log cannot be written:** no data is returned.
- **Missing or wrongly typed arguments:** rejected before the tool runs, and not logged.

## How it was tested

365 automated tests, with no model calls, cover access for every role and column, refused
writes, document visibility, limits, value figures redone in Python, and logging. They also
run on a clean Linux machine in GitHub Actions.

In a model test of 12 questions, 3 times each on two models
([EVALUATION.md](EVALUATION.md)), `claude-sonnet-5-6` was fully correct in 36 of 36 runs and
`claude-haiku-5-5` in 26 of 36, with none wrong. It is small and had one grader.

Unmeasured: real or large data, several users at once, and long or numerous documents.

## Cost and upkeep

- **Model:** about $0.036 and 7.4 s a question on Sonnet, $0.002 and 6.6 s on Haiku, from
  the model test at estimated API prices. The log does not record token costs.
- **Running:** one Postgres container and a local process.
- **Changes:** a new metric goes in `metrics.yaml`; a document section needs a summary line
  and a reload; new tables or columns need grants and tests. There are no migrations.
- **Instructions:** they are close to Claude Code's 2 KB cut-off, so a new rule means
  shortening another. A test fails if they go over.

## What would change for real use

- **Identity:** the role would come from the person's work login, mapped to a database role,
  not from how the server was started.
- **Hosting:** a shared server with encrypted connections and a secrets manager, so no
  user's machine holds a database password.
- **Logs:** central, protected from change, with a retention period.
- **Data:** a review of what may be sent to a model provider, plus migrations and backups.
- **Testing:** more real questions and more than one grader.

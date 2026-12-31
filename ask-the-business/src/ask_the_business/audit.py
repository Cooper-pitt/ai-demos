"""The tool-call log, one JSON object per line.

server.py writes it on every tool call; usage.py summarizes it.

Called by: the logged() wrapper in server.py.
Without it: there would be no record of what was asked, run or refused.
"""

import json
from datetime import UTC, datetime
from pathlib import Path


def record(
    path: Path,
    *,
    role: str,
    tool: str,
    sql: str | None,
    question: str | None,
    section: str | None,
    reason: str | None,
    duration_ms: float,
    rows: int | None,
    result_bytes: int | None,
) -> None:
    """Append one call to `path` and return None. A `reason` means refused or failed.

    Errors are not caught: if the call cannot be logged, no data is returned.

    In: the log path and the details of one call. The returned rows are not stored, only how
    many and their size.
    Why: it leaves a record of each query, question and refusal.
    """
    entry = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "role": role,
        "tool": tool,
        "sql": sql,
        "question": question,
        "section": section,
        "allowed": reason is None,
        "reason": reason,
        "duration_ms": duration_ms,
        "rows": rows,
        "result_bytes": result_bytes,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    # "a" appends, so earlier entries are never overwritten by this code.
    with path.open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\n")

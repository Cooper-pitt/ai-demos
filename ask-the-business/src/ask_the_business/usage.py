"""Summarizes the tool-call log that server.py writes: python -m ask_the_business.usage

It reports what was measured. Model token costs are not in the log, so none are shown.

Called by: a person at the command line. The server never runs it. The tests call summarize().
Without it: the log would still be written, but you would have to read it line by line.
"""

import argparse
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot.tokens import TokenType

from ask_the_business.server import LOG_PATH


def _query_key(sql: str) -> tuple:
    """The same for two queries that differ only in spacing, comments or a final semicolon.

    In: SQL text. Out: a key used to count repeats.
    """
    try:
        tokens = sqlglot.tokenize(sql, dialect="postgres")
    except sqlglot.errors.SqlglotError:
        return (sql,)
    return tuple((t.token_type, t.text) for t in tokens if t.token_type != TokenType.SEMICOLON)


def _total(entries: list[dict[str, Any]], field: str) -> int | str:
    """The sum of the values that were recorded, or "-" if none were."""
    values = [e[field] for e in entries if e.get(field) is not None]
    return sum(values) if values else "-"


def summarize(lines: list[str]) -> str:
    """Return a text report of the log lines. Unreadable lines are counted and skipped.

    In: the log file's lines. Out: totals, one row per role and tool, and repeated queries.
    Why: it shows what was used, what was refused, how long it took and what repeats.
    """
    entries: list[dict[str, Any]] = []
    unreadable = 0
    for line in lines:
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            unreadable += 1
    answered = sum(e["allowed"] for e in entries)
    out = [
        f"{len(entries)} calls: {answered} answered, {len(entries) - answered} refused or failed"
    ]
    if unreadable:
        out.append(f"{unreadable} unreadable lines skipped")

    out.append("")
    out.append(
        "role        tool                 calls  refused  median ms  max ms    rows     bytes"
    )
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for entry in entries:
        groups.setdefault((entry["role"], entry["tool"]), []).append(entry)
    for (role, tool), group in sorted(groups.items()):
        # Entries written before timing was logged have no duration, rows or size.
        times = [e["duration_ms"] for e in group if e.get("duration_ms") is not None]
        median = f"{statistics.median(times):.1f}" if times else "-"
        slowest = f"{max(times):.1f}" if times else "-"
        refused = sum(not e["allowed"] for e in group)
        rows = _total(group, "rows")
        size = _total(group, "result_bytes")
        out.append(
            f"{role:<11} {tool:<20} {len(group):>5}  {refused:>7}  {median:>9}  {slowest:>6}"
            f"  {rows:>6}  {size:>8}"
        )

    # There is no cache. This list shows whether one would be worth its upkeep.
    counts: Counter = Counter()
    text: dict[tuple, str] = {}
    for entry in entries:
        if entry.get("sql") is not None:
            key = (entry["role"], _query_key(entry["sql"]))
            shown = entry["sql"]
        elif entry.get("question") is not None:
            shown = entry["question"]
            key = (entry["role"], "search", " ".join(shown.lower().split()))
        elif entry.get("section") is not None:
            shown = entry["section"]
            key = (entry["role"], "open", shown)
        else:
            continue
        counts[key] += 1
        text.setdefault(key, " ".join(shown.split()))
    repeated = [(key, n) for key, n in counts.most_common() if n > 1]
    out.append("")
    out.append(f"Repeated queries (same role, run more than once): {len(repeated)}")
    for key, n in repeated[:10]:
        sql = text[key]
        out.append(f"  {n}x  {key[0]}: {sql if len(sql) <= 100 else sql[:97] + '...'}")
    if len(repeated) > 10:
        out.append(f"  ... and {len(repeated) - 10} more")
    return "\n".join(out)


def main() -> None:
    """Print the report for the log file, or say that there is none yet."""
    parser = argparse.ArgumentParser(description="Summarize the tool-call log.")
    parser.add_argument("--log", type=Path, default=LOG_PATH)
    path = parser.parse_args().log
    if not path.is_file():
        print(f"No calls logged yet ({path.name} not found).")
        return
    print(summarize(path.read_text(encoding="utf-8").splitlines()))


if __name__ == "__main__":
    main()

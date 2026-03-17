from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable


def now_iso() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def parse_time(value: str | None) -> str:
    """
    Parse user time input.

    Accepted:
    - None / "" => now
    - "now"     => now
    - ISO-8601  => stored as ISO-8601 (timezone-aware if provided; otherwise local tz)
    - date only "YYYY-MM-DD" => interpreted as local midnight
    """
    if value is None:
        return now_iso()
    value = value.strip()
    if not value or value.lower() == "now":
        return now_iso()

    # Support "Z"
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"

    # date-only
    if len(value) == 10 and value[4] == "-" and value[7] == "-":
        dt = datetime.fromisoformat(value)
        dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
        return dt.replace(microsecond=0).isoformat()

    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return dt.replace(microsecond=0).isoformat()


def normalize_tags(tags: str | None) -> str:
    if not tags:
        return ""
    parts = []
    for t in tags.replace(";", ",").split(","):
        t = t.strip()
        if not t:
            continue
        parts.append(t)
    unique = sorted(set(parts), key=str.lower)
    return ",".join(unique)


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def find_git_root(start: Path) -> Path | None:
    cur = start.resolve()
    if cur.is_file():
        cur = cur.parent
    for _ in range(50):
        if (cur / ".git").exists():
            return cur
        if cur.parent == cur:
            return None
        cur = cur.parent
    return None


def format_table(rows: Iterable[dict], headers: list[str]) -> str:
    rows_list = list(rows)
    widths = {h: len(h) for h in headers}
    for r in rows_list:
        for h in headers:
            widths[h] = max(widths[h], len(str(r.get(h, ""))))

    def fmt_row(r: dict) -> str:
        return "  ".join(str(r.get(h, "")).ljust(widths[h]) for h in headers)

    out = []
    out.append(fmt_row({h: h for h in headers}))
    out.append("  ".join("-" * widths[h] for h in headers))
    for r in rows_list:
        out.append(fmt_row(r))
    return "\n".join(out)
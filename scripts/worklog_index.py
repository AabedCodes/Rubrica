#!/usr/bin/env python3
"""Print a Markdown index of docs/worklog/ entries, newest first.

Usage: python scripts/worklog_index.py [--task E] [--section 3]

Replaces the hand-edited index table, which made every open PR conflict on the
same lines. Reads each entry's title, author and "Feeds report sections" line.
--task filters by task-ID prefix (E, B8, X); --section keeps entries feeding a
report section (e.g. 3 for §3).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

WORKLOG = Path(__file__).resolve().parent.parent / "docs" / "worklog"
NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-([A-Z]\d*|X)-(.+)\.md$")


def field(text: str, label: str) -> str:
    m = re.search(rf"^- \*\*{label}:\*\*\s*(.+)$", text, re.M)
    return m.group(1).strip() if m else ""


def entries(folder: Path = WORKLOG) -> list[dict]:
    out = []
    for path in folder.glob("*.md"):
        m = NAME.match(path.name)
        if not m:
            continue
        text = path.read_text(encoding="utf-8")
        title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), path.stem)
        out.append(
            {
                "date": m.group(1),
                "task": m.group(2),
                "file": path.name,
                "title": title,
                "author": field(text, "Author"),
                "sections": field(text, "Feeds report sections"),
            }
        )
    return sorted(out, key=lambda e: (e["date"], e["file"]), reverse=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--task", default="")
    ap.add_argument("--section", default="")
    args = ap.parse_args(argv)
    rows = [e for e in entries() if e["task"].startswith(args.task)]
    if args.section:
        rows = [e for e in rows if re.search(rf"§\s*{re.escape(args.section)}\b", e["sections"])]
    print("| Date | Task | Entry | Author | Feeds |")
    print("|---|---|---|---|---|")
    for e in rows:
        print(
            f"| {e['date']} | {e['task']} | [{e['title']}](docs/worklog/{e['file']}) "
            f"| {e['author']} | {e['sections']} |"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

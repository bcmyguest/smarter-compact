"""Print one row per run: report.py <tasks dir> <runs dir>.

shown = source and ticket lines the agent's tools returned; again = those it had already been shown earlier in the
session. Counting output lines covers Read, sed, grep and scripts alike. Lines under 20 characters do not count."""

import json
import re
import sqlite3
import sys
from pathlib import Path

MIN_CHARS = 20
NUMBERED = re.compile(r"^(?:\S*?:)?\s*\d+[:\t\-→ ]")


def source_lines(task):
    files = [*(task / "work/boltons").glob("*.py"), task / "work/TICKETS.md"]
    return {x.strip() for f in files for x in f.read_text().splitlines() if len(x.strip()) >= MIN_CHARS}


def result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") for p in content or [] if p.get("type") == "text")


def row(tasks, run):
    meta, grade = (json.loads((run / f"{n}.json").read_text()) for n in ("meta", "grade"))
    source = source_lines(tasks / meta["task"])
    seen, shown, again, calls, requests, peak, result = set(), 0, 0, 0, set(), 0, {}
    for line in (run / "stream.jsonl").open():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        kind, m = e.get("type"), e.get("message") or {}
        if kind == "result":
            result = e
        elif kind == "assistant":
            requests.add(m["id"])
            u = m.get("usage", {})
            sizes = (u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            peak = max(peak, sum(sizes))
            calls += sum(b.get("type") == "tool_use" for b in m["content"])
        elif kind == "user" and isinstance(m.get("content"), list):
            for b in m["content"]:
                if b.get("type") != "tool_result":
                    continue
                lines = {NUMBERED.sub("", x).strip() for x in result_text(b).splitlines()} & source
                shown += len(lines)
                again += len(lines & seen)
                seen |= lines
    trims = 0
    for db in (run / "state").rglob("*.db"):
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
            trims += conn.execute("SELECT COUNT(*) FROM events WHERE kind = 'trim'").fetchone()[0]
    return {"run": run.name, "arm": meta["arm"], "task": meta["task"], "exit": meta["exit"],
            "minutes": round(meta["seconds"] / 60, 1), "fixed": len(grade["fixed"]), "tickets": grade["tickets"],
            "broke": len(grade["new_failures"]), "calls": calls, "requests": len(requests), "shown": shown,
            "again": again, "trims": trims, "peak": peak, "cost": round(result.get("total_cost_usd") or 0, 3),
            "end": result.get("subtype")}


if __name__ == "__main__":
    rows = [row(Path(sys.argv[1]), p.parent) for p in sorted(Path(sys.argv[2]).glob("*/grade.json"))]
    if rows:
        print("\t".join(rows[0]))
        for r in rows:
            print("\t".join(str(v) for v in r.values()))

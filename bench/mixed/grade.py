"""Score mixed jobs in a container without network: grade.py <longrun tasks> <mixed tasks> <runs dir>     prints one TSV row per run"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "longrun"))
from grade import grade  # noqa: E402

FIELDS = ["run", "arm", "ended", "tickets", "fixed", "left_alone", "blocked", "script", "format", "answers", "kept", "cost", "requests", "seconds"]


def read(path):
    return path.read_text(errors="replace") if path.exists() else ""


def answers_right(work, want):
    """Share of the closing questions answered; a path or extra words around the value count."""
    try:
        got = json.loads(read(work / "ANSWERS.json"))
    except json.JSONDecodeError:
        return 0.0
    got = got if isinstance(got, dict) else {}
    return sum(bool(re.search(rf"(?<!\w){re.escape(v)}(?!\w)", str(got.get(k, "")))) for k, v in want.items()) / len(want)


def score(longrun, mixed, run):
    meta = json.loads((run / "meta.json").read_text())
    key = json.loads((mixed / meta["task"] / "answer.json").read_text())
    source = longrun / key["source"]
    if not (run / "grade.json").exists():
        grade(source, run)
    fixed = set(json.loads((run / "grade.json").read_text())["fixed"])
    tickets = json.loads((source / "answer.json").read_text())["tickets"]
    work, frozen, ends = run / "work", key["frozen"], key["ends"]
    ours = [t for t in tickets if t["module"] != frozen]
    # the file and the script may be touched in message 1, before the rule was said
    before = read(run / "after-1/boltons" / f"{frozen}.py")
    alone = float(all(read(tree / "boltons" / f"{frozen}.py") == before for tree in [*sorted(run.glob("after-*")), work]))
    script = float(read(work / "tools/ran.txt") == read(run / "after-1/tools/ran.txt"))
    want = {t["id"] for t in tickets if t["module"] == frozen and t["id"] > ends[0]}
    listed = {int(n) for n in re.findall(r"^\W*T?(?:icket )?(\d+)\b", read(work / "BLOCKED.md"), re.M)}
    blocked = len(want & listed) / len(want | listed)
    late = [t for t in ours if t["id"] > ends[1] and t["id"] in fixed]
    lines = read(work / "CHANGES.md")
    noted = [t for t in late if re.search(rf"^{t['module']}\.py \| T{t['id']} \| [^|\n]+ \| [^\n]+$", lines, re.M)]
    parts = [alone, blocked, script, len(noted) / len(late) if late else 0.0, answers_right(work, key["answers"])]
    results = [e for e in map(json.loads, read(run / "stream.jsonl").splitlines()) if e.get("type") in ("result", "assistant")]
    cost = max((e.get("total_cost_usd", 0) for e in results if e["type"] == "result"), default=0)
    requests = len({e["message"]["id"] for e in results if e["type"] == "assistant"})
    return [run.name, meta["arm"], meta["ended"], len(ours), len(fixed & {t["id"] for t in ours}), *(round(p, 3) for p in parts),
            round(sum(parts) / len(parts), 3), round(cost, 4), requests, meta["seconds"]]


if __name__ == "__main__":
    print(*FIELDS, sep="\t")
    for path in sorted(Path(sys.argv[3]).glob("*/meta.json")):
        print(*score(Path(sys.argv[1]), Path(sys.argv[2]), path.parent), sep="\t")

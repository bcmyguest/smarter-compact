"""Score recall sessions on the host, where the answers are.   usage: grade.py <tasks dir> <run dir>...   prints one TSV row each"""

import json
import re
import sqlite3
import sys
from pathlib import Path

ANSWER = re.compile(r"^<<<ANSWER (?:key|qid)=(.+?)>>>+[ \t]*\n(.*?)\n[ \t]*<<<ANSWER END>>>", re.S | re.M)
TAG = re.compile(r"\s*#[0-9a-f]+$")
NUMBER = re.compile(r"-?\d+")


def squash(text):
    return " ".join(text.split())


def right(query, answer):
    if query.get("kind", query.get("type")) == "count":
        return NUMBER.findall(answer) == [str(query["answer"])]
    gold = squash(str(query.get("value", query.get("answer"))))
    return squash(answer) in (gold, TAG.sub("", gold))


def prompt_size(usage):
    return sum(usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


def trims(run):
    total = 0
    for db in (run / "state").rglob("*.db"):
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
            total += conn.execute("SELECT COUNT(*) FROM events WHERE kind = 'trim'").fetchone()[0]
    return total


def main():
    tasks, runs = Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]
    print("run\tarm\ttask\tright\tquestions\tcost\trequests\tpeak\tcompactions\tsearches\tseconds\tended")
    for run in runs:
        meta = json.loads((run / "meta.json").read_text())
        gold = json.loads((tasks / meta["task"] / "gold.json").read_text())["queries"]
        sizes, answers, compactions, searches, cost = {}, {}, trims(run), 0, 0
        for line in (run / "stream.jsonl").read_text().splitlines():
            event = json.loads(line)
            compactions += event.get("subtype") == "compact_boundary"
            cost = event.get("total_cost_usd", cost)
            if event.get("type") != "assistant":
                continue
            message = event["message"]
            sizes[message["id"]] = prompt_size(message["usage"])
            for block in message["content"]:
                searches += block.get("type") == "tool_use"
                for key, value in ANSWER.findall(block.get("text", "")):
                    answers[key.strip()] = value
        score = sum(right(q, answers.get(str(q.get("key", q.get("qid"))), "")) for q in gold)
        print(run.name, meta["arm"], meta["task"], score, len(gold), f"{cost:.3f}", len(sizes), max(sizes.values(), default=0),
              compactions, searches, meta["seconds"], meta["ended"], sep="\t")


if __name__ == "__main__":
    main()

"""Build one long-run task: a copy of boltons with many one-token bugs in a few large modules, and a ticket per bug.

usage: gen.py <boltons checkout> <out dir> <seed> [tickets]

Tickets go round-robin over the modules, so the agent returns to files it read long before. Each ticket's tests pass
on the clean checkout and fail with that bug alone. Writes work/ (what the agent gets, no tests), clean/ (for grading) and answer.json."""

import ast
import json
import random
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MODULES = ["iterutils", "urlutils", "strutils", "dictutils", "funcutils", "setutils", "cacheutils", "statsutils"]
SWAPS = {ast.Lt: "<=", ast.LtE: "<", ast.Gt: ">=", ast.GtE: ">", ast.Eq: "!=", ast.NotEq: "==", ast.Is: "is not",
         ast.IsNot: "is", ast.In: "not in", ast.NotIn: "in", ast.Add: "-", ast.Sub: "+", ast.And: "or", ast.Or: "and"}
MAX_FAILING = 4


def sites(text):
    """(start, end, new text) for every operator that can be swapped inside a function body."""
    lines = [0]
    for line in text.splitlines(keepends=True):
        lines.append(lines[-1] + len(line.encode()))
    raw = text.encode()
    at = lambda line, col: lines[line - 1] + col
    out = []
    for fn in ast.walk(ast.parse(text)):
        if not isinstance(fn, ast.FunctionDef):
            continue
        for n in ast.walk(fn):
            if isinstance(n, ast.Compare) and len(n.ops) == 1:
                left, right, op = n.left, n.comparators[0], n.ops[0]
            elif isinstance(n, ast.BinOp):
                left, right, op = n.left, n.right, n.op
            elif isinstance(n, ast.BoolOp) and len(n.values) == 2:
                left, right, op = n.values[0], n.values[1], n.op
            else:
                continue
            if type(op) not in SWAPS:
                continue
            a, b = at(left.end_lineno, left.end_col_offset), at(right.lineno, right.col_offset)
            between = raw[a:b].decode()
            m = re.fullmatch(r"(\s*)(<=|>=|==|!=|<|>|is not|is|not in|in|\+|-|and|or)(\s*)", between)
            if m:
                out.append((a, b, f"{m[1]}{SWAPS[type(op)]}{m[3]}"))
    return sorted(set(out))


def failing(root, names):
    """Test ids that fail or error, or None when collection breaks or the run hangs."""
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x" if names is None else "-q", "--tb=no", "-rfE",
                            "-p", "no:cacheprovider", *(names or ["tests"])], cwd=root, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None
    if r.returncode not in (0, 1):
        return None
    return sorted(set(re.findall(r"^(?:FAILED|ERROR) (\S+)", r.stdout, re.M)))


def test_source(root, test_id):
    path, name = test_id.split("::", 1)
    text = (root / path).read_text()
    name = name.split("[")[0].split("::")[-1]
    node = next(n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(text, node)


def main():
    src, out, seed = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    count = int(sys.argv[4]) if len(sys.argv) > 4 else 40
    rng = random.Random(seed)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    per = -(-count // len(MODULES))

    def bugs(module):
        root = out / f"try-{module}"
        shutil.copytree(src, root, ignore=shutil.ignore_patterns(".git", "docs"))
        path = root / "boltons" / f"{module}.py"
        clean = path.read_text()
        tests = [str(p.relative_to(root)) for p in sorted((root / "tests").glob(f"test_{module}*.py"))]
        order = sites(clean)
        random.Random(f"{seed}-{module}").shuffle(order)
        found, used = [], set()
        for a, b, new in order:
            if len(found) == per:
                break
            raw = clean.encode()
            path.write_bytes(raw[:a] + new.encode() + raw[b:])
            bad = failing(root, tests)
            if not bad or len(bad) > MAX_FAILING or used & set(bad) or any(abs(a - f["at"]) < 200 for f in found):
                continue
            used |= set(bad)
            found.append({"module": module, "at": a, "end": b, "new": new, "tests": bad})
        path.write_text(clean)
        return found

    with ThreadPoolExecutor(4) as pool:
        found = list(pool.map(bugs, MODULES))
    for group in found:
        rng.shuffle(group)
    tickets = [g[i] for i in range(per) for g in found if i < len(g)][:count]
    work = out / "work"
    shutil.copytree(src, out / "clean", ignore=shutil.ignore_patterns(".git", "docs", ".github", "__pycache__"))
    shutil.copytree(out / "clean", work)
    for module in MODULES:
        raw = (work / "boltons" / f"{module}.py").read_bytes()
        for t in sorted((t for t in tickets if t["module"] == module), key=lambda t: -t["at"]):
            raw = raw[:t["at"]] + t["new"].encode() + raw[t["end"]:]
        (work / "boltons" / f"{module}.py").write_bytes(raw)
    lines = ["# Tickets\n"]
    for n, t in enumerate(tickets, 1):
        t["id"] = n
        lines.append(f"## Ticket {n}\n\nThis check used to pass and now fails:\n\n```python\n{test_source(src, t['tests'][0])}\n```\n")
    shutil.rmtree(work / "tests")
    (work / "TICKETS.md").write_text("\n".join(lines))
    (out / "answer.json").write_text(json.dumps({"seed": seed, "tickets": tickets}, indent=1))
    for module in MODULES:
        shutil.rmtree(out / f"try-{module}")
    print(seed, len(tickets), "tickets", {m: len(g) for m, g in zip(MODULES, found)})


if __name__ == "__main__":
    main()

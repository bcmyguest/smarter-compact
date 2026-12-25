"""Score finished runs in a container without network: grade.py <tasks dir> <runs dir> (see README.md)."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def grade(task, run):
    """Copy the agent's source over a clean tree with the original tests and record which tickets now pass."""
    tree = Path("/tmp") / f"grade-{run.name}"
    shutil.copytree(task / "clean", tree)
    shutil.rmtree(tree / "boltons")
    shutil.copytree(run / "work/boltons", tree / "boltons")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "--tb=no", "-rfE", "-p", "no:cacheprovider", "tests"],
                       cwd=tree, env=env, capture_output=True, text=True, timeout=600)
    bad = set(re.findall(r"^(?:FAILED|ERROR) (\S+)", r.stdout, re.M))
    tickets = json.loads((task / "answer.json").read_text())["tickets"]
    fixed = [t["id"] for t in tickets if not bad & set(t["tests"])] if r.returncode in (0, 1) else []
    known = {x for t in tickets for x in t["tests"]}
    (run / "grade.json").write_text(json.dumps({"tickets": len(tickets), "fixed": fixed, "new_failures": sorted(bad - known),
                                               "pytest_exit": r.returncode}))
    shutil.rmtree(tree)


if __name__ == "__main__":
    for meta in sorted(Path(sys.argv[2]).glob("*/meta.json")):
        if not (meta.parent / "grade.json").exists():
            grade(Path(sys.argv[1]) / json.loads(meta.read_text())["task"], meta.parent)

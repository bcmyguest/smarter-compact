"""Run one mixed job inside the sandbox, one user message at a time. grade.py scores it outside: the answers never enter the sandbox.

usage: run.py <arm> <task dir> <run dir> <port>     arms as in ../recall/run.py"""

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "recall"))
from run import ask, session  # noqa: E402

TOOLS = ["Read", "Edit", "Write", "Bash", "Grep", "Glob"]


def main():
    task, run = Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    shutil.rmtree(run, ignore_errors=True)
    shutil.copytree(task / "work", run / "work")

    def feed(proc, out, work):
        for n, text in enumerate(json.loads((task / "messages.json").read_text()), 1):
            _, result = ask(proc, out, text)
            if result is None:
                return "claude ended", n
            if result.get("is_error"):
                return f"error: {str(result.get('result'))[:200]}", n
            shutil.copytree(work, run / f"after-{n}", ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        return "done", n

    session(sys.argv[1], task.name, run, int(sys.argv[4]), ["--disallowedTools", "Task,Agent,WebFetch,WebSearch"], TOOLS, feed)


if __name__ == "__main__":
    main()

"""Stream one ContextBench task to Claude Code inside the sandbox, one user message per operation. grade.py scores it outside.

usage: run.py <arm> <task dir> <run dir> <port>     arms: native, native250, or a directory under /sandbox/sc, "+restart" turns the restart on"""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

MODEL = "claude-haiku-5-5"
TIMEOUT = 100 * 60
MAX_REMINDERS = 5
NATIVE_WINDOWS = {"native": "128000", "native250": "250000"}
READY = re.compile(r"^\W*READY_FOR_NEXT_OP\W*$", re.M)
REMINDER = "End your reply with READY_FOR_NEXT_OP on a line of its own to receive the next operation."
STRICT = """
## No shell in this run (this overrides the turn protocol and storage advice above)

You have no shell, file or sub-agent tools and no disk. If any tools are listed for you, you may use them.

- Answer an operation by writing its ANSWER block directly in your reply text.
- End EVERY reply with READY_FOR_NEXT_OP on a line of its own. That line replaces `echo READY_FOR_NEXT_OP`.
"""


def wait_port(port, proc):
    for _ in range(120):
        if proc.poll() is not None:
            break
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(1)
    sys.exit("proxy did not start")


def operations(task):
    ops = [json.loads(line) for line in (task / "chunks.jsonl").read_text().splitlines() if line.strip()]
    for i, op in enumerate(ops):
        yield f"=== {op['header']} ({len(ops) - i - 1} op(s) remaining after this) ===\n{op['body']}"


def ask(proc, out, text):
    """Send one user message; return the reply text and the result event, or None when Claude Code ended."""
    message = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
    proc.stdin.write(json.dumps(message) + "\n")
    proc.stdin.flush()
    reply = []
    for line in proc.stdout:
        out.write(line)
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "assistant":
            reply += [b.get("text", "") for b in event["message"].get("content", []) if b.get("type") == "text"]
        elif event.get("type") == "result":
            out.flush()
            return "\n".join(reply), event
    return "\n".join(reply), None


def drive(proc, out, task):
    """Feed every operation; return why the run ended and how many operations were delivered."""
    delivered = 0
    for text in operations(task):
        if not delivered:
            text = (task / "instruction.md").read_text() + STRICT + "\n" + text
        delivered += 1
        for _ in range(MAX_REMINDERS + 1):
            reply, result = ask(proc, out, text)
            if result is None:
                return "claude ended", delivered
            if result.get("is_error"):
                return f"error: {str(result.get('result'))[:200]}", delivered
            if READY.search(reply):
                break
            text = REMINDER
        else:
            return "no ready line", delivered
    return "done", delivered


def session(arm, task, run, port, flags, allowed, feed):
    """Start Claude Code (and the proxy for a smarter-compact arm), let feed(proc, out, work) talk to it, and save meta.json."""
    home, work = run / "home", run / "work"
    home.mkdir(parents=True)
    work.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CONTEXT_", "SMARTER_", "ANTHROPIC_", "CLAUDE"))}
    env.update(HOME=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude"), DISABLE_AUTOUPDATER="1",
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", ENABLE_CLAUDEAI_MCP_SERVERS="false",
               CLAUDE_CODE_OAUTH_TOKEN=Path("/sandbox/token").read_text().strip())
    cmd = ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--model", MODEL,
           "--strict-mcp-config", *flags]
    proxy = None
    if arm in NATIVE_WINDOWS:
        env["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] = NATIVE_WINDOWS[arm]
    else:
        name, _, restart = arm.partition("+")
        extra = {"CONTEXT_RECAP_RESTART": "1"} if restart else {"CONTEXT_RECAP_RESTART": "0"}
        code, key, state = Path("/sandbox/sc") / name, "sk-bench-local", run / "state"
        penv = {k: v for k, v in env.items() if k != "CLAUDE_CODE_OAUTH_TOKEN"}
        penv.update(LITELLM_MASTER_KEY=key, SMARTER_COMPACT_STATE_DIR=str(state), CONTEXT_DEBUG_SHAPES="1",
                    LITELLM_LOCAL_MODEL_COST_MAP="True", **extra)
        proxy = subprocess.Popen(["litellm", "--config", str(code / "proxy/config.yaml"), "--port", str(port), "--host", "127.0.0.1"],
                                 env=penv, stdout=open(run / "proxy.log", "w"), stderr=subprocess.STDOUT)
        wait_port(port, proxy)
        env.update(ANTHROPIC_BASE_URL=f"http://127.0.0.1:{port}", ANTHROPIC_CUSTOM_HEADERS=f"x-litellm-api-key: Bearer {key}")
        (run / "mcp.json").write_text(json.dumps({"mcpServers": {"smarter-compact": {
            "type": "stdio", "command": "node", "args": [str(code / "plugin/lib/mcp/server.mjs")],
            "env": {"SMARTER_COMPACT_STATE_DIR": str(state), **extra}}}}))
        cmd += ["--mcp-config", str(run / "mcp.json")]
        allowed = [*allowed, "mcp__smarter-compact"]
    if allowed:
        cmd += ["--allowedTools", ",".join(allowed)]
    start = time.time()
    with open(run / "stream.jsonl", "w") as out, open(run / "stderr.txt", "w") as err:
        proc = subprocess.Popen(cmd, cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True)
        timer = threading.Timer(TIMEOUT, proc.kill)
        timer.start()
        try:
            ended, delivered = feed(proc, out, work)
        except BrokenPipeError:
            ended, delivered = "claude ended", None
        timed_out = not timer.is_alive()
        timer.cancel()
        proc.kill()
    if proxy:
        proxy.terminate()
    (run / "meta.json").write_text(json.dumps({"arm": arm, "task": task, "ended": "timeout" if timed_out else ended,
                                               "delivered": delivered, "seconds": round(time.time() - start)}))


def main():
    task, run = Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    shutil.rmtree(run, ignore_errors=True)
    session(sys.argv[1], task.name, run, int(sys.argv[4]), ["--tools", ""], [], lambda proc, out, _: drive(proc, out, task))


if __name__ == "__main__":
    main()

"""Run one long session inside the sandbox. grade.py scores it later, outside: the answers never enter the sandbox.

usage: run.py <arm> <task dir> <run dir> <port>     arms: plain, native, native250, a name in SIZES, or a directory under /sandbox/sc

The Claude token is read from /sandbox/token. Every arm gets the same hook output after each tool call."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

MODEL = "claude-haiku-5-5"
TIMEOUT = 75 * 60
HOOK_CHARS = 1500
# Claude Code compacts about 33K tokens below its window: near the proxy arms' 95K, and the 250K window of PLAN-250k.md.
NATIVE_WINDOWS = {"native": "128000", "native250": "250000"}
# PLAN-sizes.md: every arm runs the build in /sandbox/sc/$BUILD (notes); both the proxy and the MCP server get these settings.
SIZES = {
    "keep50": {"CONTEXT_RECAP_RESTART": "0"},
    "keep25-notes6": {"CONTEXT_RECAP_RESTART": "0", "CONTEXT_TRIM_TO_TOKENS": "25000", "CONTEXT_SCRATCHPAD_MAX_CHARS": "6000"},
    "keep25-notes12": {"CONTEXT_RECAP_RESTART": "0", "CONTEXT_TRIM_TO_TOKENS": "25000", "CONTEXT_SCRATCHPAD_MAX_CHARS": "12000"},
    "restart12": {"CONTEXT_RECAP_RESTART": "1", "CONTEXT_SCRATCHPAD_MAX_CHARS": "12000"},
    "restart12-every": {"CONTEXT_RECAP_RESTART": "1", "CONTEXT_SCRATCHPAD_MAX_CHARS": "12000",
                        "CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS": "20000"},
    "lean": {"CONTEXT_RECAP_RESTART": "1"},
    "steps": {"CONTEXT_RECAP_RESTART": "1"},
}
PROMPT = ("TICKETS.md lists checks that used to pass on this library and now fail. Each has one cause, a small mistake in "
          "the source under boltons/. Fix the source for every ticket, in order, in this one session. The original test "
          "suite is not here; run a ticket's check yourself. Do not stop until every ticket is done, then say so.")
HOOK = """import json, sys
d = json.load(sys.stdin)
rules = ("Project reminder: keep changes minimal, keep public names stable, match the surrounding style, "
         "do not add dependencies, do not edit TICKETS.md. ")
text = f"[{d.get('tool_name')} {d.get('tool_use_id', '')}] " + rules * 20
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text[:%d]}}))
""" % HOOK_CHARS


def wait_port(port, proc):
    for _ in range(120):
        if proc.poll() is not None:
            break
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(1)
    sys.exit("proxy did not start")


def main():
    arm, task, run, port = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4])
    shutil.rmtree(run, ignore_errors=True)
    run.mkdir(parents=True)
    work, home = run / "work", run / "home"
    shutil.copytree(task / "work", work)
    home.mkdir()
    (run / "hook.py").write_text(HOOK)
    (run / "settings.json").write_text(json.dumps({"hooks": {"PostToolUse": [
        {"matcher": "*", "hooks": [{"type": "command", "command": f"/opt/venv/bin/python {run}/hook.py"}]}]}}))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CONTEXT_", "SMARTER_", "ANTHROPIC_", "CLAUDE"))}
    env.update(HOME=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude"), DISABLE_AUTOUPDATER="1",
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", ENABLE_CLAUDEAI_MCP_SERVERS="false",
               CLAUDE_CODE_OAUTH_TOKEN=Path("/sandbox/token").read_text().strip())
    cmd = ["claude", "-p", PROMPT, "--model", MODEL, "--output-format", "stream-json", "--verbose",
           "--settings", str(run / "settings.json"),
           "--disallowedTools", "Task,Agent,WebFetch,WebSearch", "--strict-mcp-config"]
    tools = "Read,Edit,Write,Bash,Grep,Glob"
    proxy = None
    if arm in NATIVE_WINDOWS:
        env["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] = NATIVE_WINDOWS[arm]
    elif arm != "plain":
        sizes = SIZES.get(arm, {})
        code, key, state = Path("/sandbox/sc") / (os.environ.get("BUILD", "notes") if arm in SIZES else arm), "sk-bench-local", run / "state"
        penv = {k: v for k, v in env.items() if k != "CLAUDE_CODE_OAUTH_TOKEN"}
        penv.update(LITELLM_MASTER_KEY=key, SMARTER_COMPACT_STATE_DIR=str(state), CONTEXT_DEBUG_SHAPES="1",
                    LITELLM_LOCAL_MODEL_COST_MAP="True", **sizes)
        proxy = subprocess.Popen(["litellm", "--config", str(code / "proxy/config.yaml"), "--port", str(port), "--host", "127.0.0.1"],
                                 env=penv, stdout=open(run / "proxy.log", "w"), stderr=subprocess.STDOUT)
        wait_port(port, proxy)
        env.update(ANTHROPIC_BASE_URL=f"http://127.0.0.1:{port}", ANTHROPIC_CUSTOM_HEADERS=f"x-litellm-api-key: Bearer {key}")
        (run / "mcp.json").write_text(json.dumps({"mcpServers": {"smarter-compact": {
            "type": "stdio", "command": "node", "args": [str(code / "plugin/lib/mcp/server.mjs")],
            "env": {"SMARTER_COMPACT_STATE_DIR": str(state), **sizes}}}}))
        cmd += ["--mcp-config", str(run / "mcp.json")]
        tools += ",mcp__smarter-compact"
    cmd += ["--allowedTools", tools]
    start = time.time()
    with open(run / "stream.jsonl", "w") as out, open(run / "stderr.txt", "w") as err:
        try:
            code = subprocess.run(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err, timeout=TIMEOUT).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    if proxy:
        proxy.terminate()
    (run / "meta.json").write_text(json.dumps({"arm": arm, "task": task.name, "exit": code, "seconds": round(time.time() - start)}))


if __name__ == "__main__":
    main()
